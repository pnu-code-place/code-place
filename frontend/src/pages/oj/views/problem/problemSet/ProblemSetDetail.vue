<template>
  <main>
    <router-link :to="{ name: 'problem-set' }" class="back-link">
      <Icon type="chevron-left"></Icon>
      문제집 목록
    </router-link>

    <template v-if="problemSet">
      <section class="set-card">
        <header class="card-header">
          <div>
            <h2>{{ problemSet.title }}</h2>
            <p>{{ problemSet.description }}</p>
          </div>
          <span v-if="!loading" class="problem-count">
            {{ problems.length }}문제
          </span>
        </header>
        <ProblemSetProgress :problems="problems" />
      </section>

      <ProblemListTable
        :problemList="sortedProblems"
        :loading="loading"
        :skeletonCount="problemSet.problemIds.length"
        :showSolvedStatus="isAuthenticated"
        :sort="sort"
        @sort-change="sort = $event"
        @select-tag="showTag"
      />
    </template>

    <p v-else class="set-card not-found">문제집을 찾을 수 없습니다.</p>
  </main>
</template>

<script>
import { mapGetters } from "vuex"
import ProblemListTable from "../problemList/problemListComponent/ProblemListTable.vue"
import ProblemSetProgress from "./ProblemSetProgress.vue"
import { PROBLEM_SETS, fetchProblemMap, pickProblems } from "./problemSets"

const DIFFICULTY_ORDER = { VeryLow: 1, Low: 2, Mid: 3, High: 4, VeryHigh: 5 }

const SORT_VALUES = {
  id: (problem) => new Date(problem.create_time).getTime(),
  difficulty: (problem) => DIFFICULTY_ORDER[problem.difficulty] || 0,
  accepted: (problem) => problem.accepted_number,
  ac_rate: (problem) =>
    problem.submission_number
      ? problem.accepted_number / problem.submission_number
      : 0,
}

export default {
  name: "ProblemSetDetail",
  components: { ProblemListTable, ProblemSetProgress },
  data() {
    return {
      problemMap: {},
      loading: true,
      sort: "",
    }
  },
  computed: {
    ...mapGetters(["isAuthenticated"]),
    problemSet() {
      return PROBLEM_SETS.find(
        (set) => String(set.id) === String(this.$route.params.setID),
      )
    },
    problems() {
      return this.problemSet
        ? pickProblems(this.problemSet, this.problemMap)
        : []
    },
    // 정렬하지 않으면 문제집에 지정한 순서를 그대로 쓴다
    sortedProblems() {
      if (!this.sort) return this.problems
      const cut = this.sort.lastIndexOf("_")
      const value = SORT_VALUES[this.sort.slice(0, cut)]
      const sign = this.sort.slice(cut + 1) === "asc" ? 1 : -1
      return [...this.problems].sort((a, b) => sign * (value(a) - value(b)))
    },
  },
  watch: {
    isAuthenticated() {
      this.load()
    },
  },
  mounted() {
    this.load()
  },
  methods: {
    async load() {
      try {
        this.problemMap = await fetchProblemMap()
      } finally {
        this.loading = false
      }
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

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;

  h2 {
    font-size: 20px;
    color: #14141f;
  }

  p {
    margin-top: 4px;
    font-size: 14px;
    color: #7b8191;
  }
}

.problem-count {
  flex-shrink: 0;
  padding: 4px 12px;
  border-radius: 999px;
  background: #eeeffe;
  color: #5b64ed;
  font-size: 13px;
  font-weight: 700;
}

.set-card {
  margin-bottom: 16px;
}
</style>
