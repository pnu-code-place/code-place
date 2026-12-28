<template>
  <table>
    <thead>
      <tr>
        <!-- 문제 번호(#) 헤더: 클릭 시 최신순 ↔ 오래된순 토글 정렬 -->
        <th class="th-first">
          <button
            type="button"
            class="sort-header-button"
            @click="changeSort('id')"
          >
            {{ $t("m.Th_Problem_Id") }}
            <i :class="sortIconClass('id')"></i>
          </button>
        </th>
        <th class="th-second">{{ $t("m.Th_Problem_Title") }}</th>
        <th class="th-third">
          <button
            type="button"
            class="sort-header-button"
            @click="changeSort('difficulty')"
          >
            {{ $t("m.Th_Problem_Difficulty") }}
            <i :class="sortIconClass('difficulty')"></i>
          </button>
        </th>
        <th class="th-fourth">
          <button
            type="button"
            class="sort-header-button"
            @click="changeSort('accepted')"
          >
            {{ $t("m.Th_Problem_Num_Success") }}
            <i :class="sortIconClass('accepted')"></i>
          </button>
        </th>
        <th class="th-fifth">
          <button
            type="button"
            class="sort-header-button"
            @click="changeSort('ac_rate')"
          >
            {{ $t("m.Th_Problem_AC_Rate") }}
            <i :class="sortIconClass('ac_rate')"></i>
          </button>
        </th>
      </tr>
    </thead>
    <tbody v-if="loading">
      <tr
        v-for="index in skeletonRowCount"
        :key="`problem-list-skeleton-${index}`"
        class="skeleton-row"
      >
        <td class="td-first">
          <span class="skeleton-block skeleton-id"></span>
        </td>
        <td class="td-second">
          <span class="skeleton-block skeleton-title"></span>
          <div v-if="showTags" class="skeleton-meta-row">
            <span class="skeleton-block skeleton-chip"></span>
            <span
              class="skeleton-block skeleton-chip skeleton-chip-short"
            ></span>
            <span
              class="skeleton-block skeleton-chip skeleton-chip-short"
            ></span>
          </div>
        </td>
        <td class="td-third">
          <span class="skeleton-block skeleton-difficulty"></span>
        </td>
        <td class="td-fourth">
          <span class="skeleton-block skeleton-number"></span>
        </td>
        <td class="td-fifth">
          <span class="skeleton-block skeleton-rate"></span>
        </td>
      </tr>
    </tbody>
    <template v-else-if="this.problemList.length !== 0">
      <tbody>
        <tr v-for="problem in this.problemList" :key="problem._id">
          <td class="td-first">
            <div
              class="problem-id-wrapper"
              :class="{
                'is-solved': showSolvedStatus && problem.my_status === 0,
              }"
            >
              <span>{{ problem._id }}</span>
              <span
                v-if="showSolvedStatus && problem.my_status === 0"
                class="problem-solved"
                role="img"
                :aria-label="$t('m.Problem_Solved')"
              >
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 16 16"
                  fill="none"
                  aria-hidden="true"
                  focusable="false"
                >
                  <path
                    d="m3 8 3.2 3.2 6.8-7"
                    stroke="currentColor"
                    stroke-width="2.2"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
              </span>
            </div>
          </td>
          <td
            class="td-second"
            @click="enterProblemDetail(problem._id, problem.title)"
          >
            <div class="problem-title-wrapper">
              <span class="problemTitle">
                {{ problem.title }}
              </span>
              <!-- 최근 7일 이내 등록된 신규 문제 NEW 뱃지 -->
              <span v-if="problem.is_new" class="badge-new">NEW</span>
            </div>
            <div v-if="showTags" class="problem-meta-row">
              <FieldCategoryBox
                :boxType="true"
                :field="problem.field"
                :value="FIELD_MAP[problem.field].value"
              />
              <button
                v-for="category in getProblemTags(problem)"
                :key="problem._id + '-' + category"
                type="button"
                class="tag-filter-button"
                @click.stop="selectTag(category)"
              >
                <FieldCategoryBox :value="'#' + category" />
              </button>
            </div>
          </td>
          <td class="td-third" style="font-weight: bold; font-size: 14px">
            <div
              class="difficulty-badge"
              :style="{
                borderColor: DIFFICULTY_MAP[problem.difficulty].textColor,
              }"
            >
              {{ DIFFICULTY_MAP[problem.difficulty].value }}
            </div>
          </td>
          <td class="td-fourth" style="font-size: 13px">
            {{ problem.accepted_number + "명" }}
          </td>
          <td class="td-fifth" style="font-size: 13px">
            {{
              problem.submission_number == 0
                ? "없음"
                : Math.floor(
                    (problem.accepted_number / problem.submission_number) * 100,
                  ) + "%"
            }}
          </td>
        </tr>
      </tbody>
    </template>
  </table>
</template>

<script>
import { trackEvent } from "@/utils/analytics"
import FieldCategoryBox from "../../../../components/FieldCategoryBox.vue"
import { DIFFICULTY_MAP, FIELD_MAP } from "../../../../../../utils/constants"

export default {
  name: "ProblemListTable",
  components: { FieldCategoryBox },
  props: {
    problemList: {
      type: Array,
      default: () => [],
    },
    showTags: {
      type: Boolean,
      default: true,
    },
    showSolvedStatus: {
      type: Boolean,
      default: false,
    },
    sort: {
      type: String,
      default: "",
    },
    loading: {
      type: Boolean,
      default: false,
    },
    skeletonCount: {
      type: Number,
      default: 15,
    },
    // GA4 문제 클릭 이벤트에 남길 진입 경로
    entrySource: {
      type: String,
      default: "problem_list",
    },
    // 문제 클릭 이벤트에 함께 보낼 값 (예: 문제집 번호)
    entryParams: {
      type: Object,
      default: () => ({}),
    },
    problemQuery: {
      type: Object,
      default: () => ({}),
    },
  },
  methods: {
    enterProblemDetail(problemId, problemTitle) {
      trackEvent("problem_click", {
        problem_id: problemId,
        entry_source: this.entrySource,
        ...this.entryParams,
      })
      this.$router.push({
        name: "problem-details",
        params: { problemID: problemId, problemTitle: problemTitle },
        query: this.problemQuery,
      })
    },
    selectTag(category) {
      this.$emit("select-tag", category)
    },
    getProblemTags(problem) {
      return Array.isArray(problem.tags) ? problem.tags : []
    },
    changeSort(field) {
      const defaultDirection = field === "difficulty" ? "asc" : "desc"
      const ascSort = `${field}_asc`
      const descSort = `${field}_desc`
      const defaultSort = `${field}_${defaultDirection}`
      const reverseSort = defaultDirection === "asc" ? descSort : ascSort
      const nextSort =
        this.sort === defaultSort
          ? reverseSort
          : this.sort === reverseSort
            ? ""
            : defaultSort
      this.$emit("sort-change", nextSort)
    },
    sortIconClass(field) {
      if (this.sort === `${field}_asc`) {
        return "fas fa-sort-up active"
      }
      if (this.sort === `${field}_desc`) {
        return "fas fa-sort-down active"
      }
      return "fas fa-sort"
    },
  },
  computed: {
    DIFFICULTY_MAP() {
      return DIFFICULTY_MAP
    },
    FIELD_MAP() {
      return FIELD_MAP
    },
    skeletonRowCount() {
      return Math.min(Math.max(this.skeletonCount || 15, 5), 20)
    },
  },
}
</script>

<style scoped lang="less">
.problemListTable {
  background-color: #ffffff;
  border-radius: 7px;
  border: 1px solid #dedede;
  width: 100%;
  padding-left: 30px;
  padding-right: 30px;
  margin-bottom: 20px;
  transition: all 0.3s cubic-bezier(0.25, 0.8, 0.25, 1);
  overflow-x: auto;

  @media (max-width: 768px) {
    padding-left: 12px;
    padding-right: 12px;
  }
}

.noProblemListBox {
  width: 100%;
  padding: 30px;
  text-align: center;
}

table {
  background-color: var(--box-background-color);
  border: 1px solid #dedede;
  padding-right: 20px;
  padding-left: 20px;
  font-size: 0.9em;
  width: 100%;
  border-radius: 7px;
  border-spacing: 0;
  overflow: hidden;
  table-layout: fixed;
}
table:hover {
  border: 1px solid #cccccc;
}

th {
  font-size: 1.3em;
}

.sort-header-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0;
  color: inherit;
  font: inherit;
  font-weight: bold;
  white-space: nowrap;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.sort-header-button i {
  color: #a5adba;
  font-size: 11px;
}

.sort-header-button i.active,
.sort-header-button:hover i {
  color: #4a86c0;
}

th:first-child {
  text-align: center;
}

th {
  text-align: center;
}

thead {
  font-weight: bold;
  color: #7e7e7e;

  .th-first {
    width: 13%;
    white-space: nowrap;
  }

  .th-second {
    width: 45%;
    text-align: left;
    padding-left: 70px;
  }

  .th-third {
    width: 14%;
    white-space: nowrap;
  }

  .th-fourth {
    width: 14%;
    white-space: nowrap;
  }

  .th-fifth {
    width: 14%;
    white-space: nowrap;
  }
}

tbody {
  tr {
    font-size: 1.05em;
    td:first-child {
      font-size: 1.2em;
      text-align: center;
      font-weight: bold;
    }

    .td-first {
      white-space: nowrap;
    }

    .problem-id-wrapper {
      position: relative;
      display: inline-flex;
      align-items: center;

      &.is-solved {
        color: #23824e;
      }
    }

    .problem-solved {
      position: absolute;
      top: 50%;
      left: 100%;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 16px;
      height: 16px;
      margin-left: 5px;
      transform: translateY(-50%);
    }

    td:nth-child(2) {
      text-align: left;
      padding-left: 70px;
    }

    td {
      text-align: center;
    }

    .problem-title-wrapper {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      margin-bottom: 6px;
      vertical-align: middle;
    }

    .problemTitle {
      font-weight: bold;
      cursor: pointer;
      font-size: medium;
      line-height: 1.4;
    }

    .problemTitle:hover {
      color: #4a86c0;
    }

    /* 공지사항과 동일한 그린 톤의 신규 문제 NEW 뱃지 */
    .badge-new {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
      font-weight: 700;
      color: #16a34a;
      background-color: #dcfce7;
      border-radius: 6px;
      padding: 2px 7px;
      line-height: 1.2;
      letter-spacing: 0.3px;
      white-space: nowrap;
      user-select: none;
    }

    .problem-meta-row {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 5px;
      align-items: center;
    }

    .tag-filter-button {
      appearance: none;
      display: inline-flex;
      align-items: center;
      max-width: 100%;
      min-width: 0;
      margin: 0;
      padding: 0;
      border: 0;
      border-radius: 999px;
      background: transparent;
      font: inherit;
      cursor: pointer;

      &:focus-visible {
        outline: 2px solid #4a86c0;
        outline-offset: 2px;
      }
    }
  }
}

td,
th {
  padding: 1.3em 0.5em;
  vertical-align: center;
}

td {
  background: #fff;
  border-top: 1px solid rgba(0, 0, 0, 0.1);
}

td:nth-child(2) {
  cursor: pointer;
}

.difficulty-badge {
  white-space: nowrap;
}

.skeleton-row td {
  cursor: default;
}

.skeleton-block {
  display: inline-block;
  height: 14px;
  border-radius: 6px;
  background: #f1f3f5;
}

.skeleton-id {
  width: 48px;
}

.skeleton-title {
  width: ~"min(360px, 72%)";
  height: 18px;
}

.skeleton-meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 5px;
  margin-top: 8px;
}

.skeleton-chip {
  width: 78px;
  height: 20px;
  border-radius: 999px;
}

.skeleton-chip-short {
  width: 56px;
}

.skeleton-difficulty {
  width: 74px;
  height: 28px;
  border-radius: 999px;
}

.skeleton-number {
  width: 44px;
}

.skeleton-rate {
  width: 36px;
}
</style>
