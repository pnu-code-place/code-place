<template>
  <main>
    <router-link :to="{ name: 'problem-set' }" class="back-link">
      <Icon type="chevron-left"></Icon>
      {{ $t("m.Problem_Set_Back_To_List") }}
    </router-link>

    <template v-if="loading || problemSet">
      <section v-if="problemSet" class="set-header">
        <h2>{{ problemSet.title }}</h2>
        <p v-if="problemSet.description">{{ problemSet.description }}</p>
        <div v-if="isAuthenticated" class="progress-row">
          <ProblemSetProgress
            large
            :solved="solvedCount"
            :total="problems.length"
          />
          <router-link
            v-if="solvedCount === 0 && problems.length"
            :to="firstProblemRoute"
            class="start-button"
            @click.native="trackFirstProblemClick"
          >
            {{ $t("m.Problem_Set_Start_First") }}
          </router-link>
        </div>
        <span v-else class="problem-count">
          {{ $t("m.Problem_Set_Problem_Count", { count: problems.length }) }}
        </span>
      </section>

      <ProblemListTable
        :problemList="pagedProblems"
        :loading="loading"
        :skeletonCount="10"
        :showSolvedStatus="isAuthenticated"
        entrySource="problem_set"
        :entryParams="entryParams"
        :problemQuery="problemQuery"
        :sort="sort"
        @sort-change="changeSort"
        @select-tag="showTag"
      />
      <Pagination
        v-if="problems.length > PAGE_SIZES[0]"
        :total="problems.length"
        :page-size="limit"
        :current="currentPage"
        :page-size-opts="PAGE_SIZES"
        :show-sizer="true"
        @on-change="changePage"
        @on-page-size-change="changeLimit"
      >
      </Pagination>
    </template>

    <p v-else-if="!loading" class="set-card not-found">
      {{ $t("m.Problem_Set_Not_Found") }}
    </p>
  </main>
</template>

<script>
import { mapGetters } from "vuex"
import api from "@oj/api"
import { trackEvent } from "@/utils/analytics"
import utils from "@/utils/utils"
import Pagination from "@oj/components/Pagination"
import ProblemListTable from "../problemList/problemListComponent/ProblemListTable.vue"
import ProblemSetProgress from "./ProblemSetProgress.vue"

const PAGE_SIZES = [15, 30, 50, 100, 200]

const DIFFICULTY_ORDER = { VeryLow: 1, Low: 2, Mid: 3, High: 4, VeryHigh: 5 }

// 주소의 sort 값을 키로 바로 쓰지 않고 이름을 비교해 고른다 (CodeQL 동적 호출 경고)
const SORT_FIELDS = [
  { key: "id", value: (problem) => new Date(problem.create_time).getTime() },
  {
    key: "difficulty",
    value: (problem) => DIFFICULTY_ORDER[problem.difficulty] || 0,
  },
  { key: "accepted", value: (problem) => problem.accepted_number },
  {
    key: "ac_rate",
    value: (problem) =>
      problem.submission_number
        ? problem.accepted_number / problem.submission_number
        : 0,
  },
]

export default {
  name: "ProblemSetDetail",
  components: { Pagination, ProblemListTable, ProblemSetProgress },
  data() {
    return {
      problemSet: null,
      loading: true,
      sort: "",
      page: 1,
      limit: PAGE_SIZES[0],
      PAGE_SIZES,
    }
  },
  computed: {
    ...mapGetters(["isAuthenticated"]),
    problems() {
      return this.problemSet ? this.problemSet.problems : []
    },
    // GA4 문제 클릭 이벤트에 어느 문제집인지 함께 보낸다
    entryParams() {
      return { problem_set_id: Number(this.$route.params.setID) }
    },
    // 문제 화면에서 이 문제집의 문제 목록 패널을 띄우는 데 쓴다
    problemQuery() {
      return { set: this.$route.params.setID }
    },
    // 문제 수가 줄었거나 주소의 page가 너무 크면 마지막 페이지를 보여준다
    currentPage() {
      const lastPage = Math.max(Math.ceil(this.problems.length / this.limit), 1)
      return Math.min(this.page, lastPage)
    },
    pagedProblems() {
      const start = (this.currentPage - 1) * this.limit
      return this.sortedProblems.slice(start, start + this.limit)
    },
    // 아직 하나도 풀지 않았을 때 보여주는 버튼의 이동 주소
    firstProblemRoute() {
      const first = this.problems[0]
      return {
        name: "problem-details",
        params: { problemID: first._id, problemTitle: first.title },
        query: this.problemQuery,
      }
    },
    solvedCount() {
      return this.problems.filter((problem) => problem.my_status === 0).length
    },
    // 정렬하지 않으면 문제집에 지정한 순서를 그대로 쓴다
    sortedProblems() {
      if (!this.sort) return this.problems
      const cut = this.sort.lastIndexOf("_")
      const key = this.sort.slice(0, cut)
      const field = SORT_FIELDS.find((sortField) => sortField.key === key)
      if (!field) return this.problems
      const sign = this.sort.slice(cut + 1) === "asc" ? 1 : -1
      return [...this.problems].sort(
        (a, b) => sign * (field.value(a) - field.value(b)),
      )
    },
  },
  watch: {
    "$route.params.setID"() {
      this.loading = true
      this.load()
    },
    "$route.query"() {
      this.readQuery()
    },
    isAuthenticated() {
      this.load()
    },
  },
  created() {
    this.readQuery()
  },
  mounted() {
    this.load()
  },
  methods: {
    async load() {
      try {
        const res = await api.getProblemSet(this.$route.params.setID)
        this.problemSet = res.data.data
      } catch (e) {
        this.problemSet = null
      } finally {
        this.loading = false
      }
    },
    trackFirstProblemClick() {
      trackEvent("problem_click", {
        problem_id: this.problems[0]._id,
        entry_source: "problem_set",
        ...this.entryParams,
      })
    },
    readQuery() {
      const query = this.$route.query
      this.page = Math.max(parseInt(query.page) || 1, 1)
      const limit = parseInt(query.limit)
      this.limit = PAGE_SIZES.includes(limit) ? limit : PAGE_SIZES[0]
      this.sort = query.sort || ""
    },
    updateQuery(patch) {
      Object.assign(this, patch)
      this.$router.push({
        query: utils.filterEmptyValue({
          page: this.page > 1 ? this.page : "",
          limit: this.limit !== PAGE_SIZES[0] ? this.limit : "",
          sort: this.sort,
        }),
      })
    },
    changePage(page) {
      if (page === this.currentPage) return
      this.updateQuery({ page })
    },
    changeLimit(limit) {
      this.updateQuery({ limit, page: 1 })
    },
    changeSort(sort) {
      this.updateQuery({ sort, page: 1 })
    },
    showTag(tag) {
      this.$router.push({ name: "problem-list", query: { tag } })
    },
  },
}
</script>

<style scoped lang="less">
main {
  width: 100%;
  max-width: var(--global-width);
  padding: 0 30px;
  box-sizing: border-box;

  @media (max-width: 1024px) {
    padding: 0 20px;
  }
  @media (max-width: 768px) {
    padding: 0 14px;
  }
}

.main-title {
  margin: 0 0 25px;
  padding-left: 1%;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 16px;
  color: #59596b;
  font-weight: 600;

  &:hover {
    color: #5b64ed;
  }
}

.set-card {
  padding: 24px;
  background: #fff;
  border: 1px solid #dedede;
  border-radius: 12px;

  @media (max-width: 768px) {
    padding: 16px;
  }
}

.not-found {
  text-align: center;
  color: #7b8191;
}

.set-header {
  margin: 4px 0 24px;
  padding: 0 4px;

  h2 {
    font-size: 26px;
    font-weight: 700;
    color: #14141f;
  }

  p {
    margin-top: 6px;
    font-size: 14px;
    color: #7b8191;
    white-space: pre-line;
  }

  .progress-row,
  .problem-count {
    margin-top: 18px;
  }
}

.progress-row {
  display: flex;
  align-items: center;
  gap: 16px;
  // 버튼이 사라져도 아래 표의 위치가 바뀌지 않도록 버튼 높이만큼 확보한다
  min-height: 36px;

  .progress {
    flex: 1;
    min-width: 0;
  }
}

.start-button {
  flex-shrink: 0;
  padding: 7px 16px;
  border-radius: 8px;
  background: #5b64ed;
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  transition: background 0.2s;

  &:hover {
    background: #4a53d9;
    color: #fff;
  }
}

.problem-count {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  background: #eeeffe;
  color: #5b64ed;
  font-size: 13px;
  font-weight: 700;
}
</style>
