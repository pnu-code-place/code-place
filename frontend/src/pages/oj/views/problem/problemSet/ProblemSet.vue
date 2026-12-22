<template>
  <main>
    <h1 class="main-title">{{ $t("m.Problem_Set") }}</h1>

    <p v-if="problemSets.length === 0" class="empty-state">
      아직 등록된 문제집이 없습니다.
    </p>

    <div v-else class="card-grid">
      <router-link
        v-for="set in problemSets"
        :key="set.id"
        :to="{ name: 'problem-set-detail', params: { setID: set.id } }"
        class="set-card"
      >
        <header class="card-header">
          <div>
            <h2>{{ set.title }}</h2>
            <p>{{ set.description }}</p>
          </div>
          <span v-if="!loading" class="problem-count">
            {{ set.problems.length }}문제
          </span>
        </header>
        <ProblemSetProgress :problems="set.problems" />
      </router-link>
    </div>
  </main>
</template>

<script>
import { mapGetters } from "vuex"
import ProblemSetProgress from "./ProblemSetProgress.vue"
import { PROBLEM_SETS, fetchProblemMap, pickProblems } from "./problemSets"

export default {
  name: "ProblemSet",
  components: { ProblemSetProgress },
  data() {
    return {
      problemMap: {},
      loading: true,
    }
  },
  computed: {
    ...mapGetters(["isAuthenticated"]),
    problemSets() {
      return PROBLEM_SETS.map((set) => ({
        ...set,
        problems: pickProblems(set, this.problemMap),
      }))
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
      if (!PROBLEM_SETS.length) return
      try {
        this.problemMap = await fetchProblemMap()
      } finally {
        this.loading = false
      }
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

.empty-state {
  padding: 80px 20px;
  text-align: center;
  color: #7b8191;
  background: #fff;
  border: 1px solid #dedede;
  border-radius: 12px;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(~"min(100%, 420px)", 1fr));
  gap: 20px;
  align-items: start;
}

.set-card {
  display: block;
  color: inherit;
  transition:
    border-color 0.2s,
    box-shadow 0.2s;

  padding: 24px;
  background: #fff;
  border: 1px solid #dedede;
  border-radius: 12px;

  &:hover {
    border-color: #5b64ed;
    box-shadow: 0 4px 16px rgba(91, 100, 237, 0.14);
  }

  @media (max-width: 768px) {
    padding: 16px;
  }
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
</style>
