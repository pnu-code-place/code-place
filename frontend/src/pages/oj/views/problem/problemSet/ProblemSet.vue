<template>
  <main>
    <h1 class="main-title">{{ $t("m.Problem_Set") }}</h1>

    <p v-if="!loading && problemSets.length === 0" class="empty-state">
      {{ $t("m.Problem_Set_Empty") }}
    </p>

    <div v-else class="card-list">
      <router-link
        v-for="set in problemSets"
        :key="set.id"
        :to="{ name: 'problem-set-detail', params: { setID: set.id } }"
        class="set-card"
      >
        <div class="card-text">
          <h2>{{ set.title }}</h2>
          <p v-if="set.description">{{ set.description }}</p>
        </div>
        <ProblemSetProgress
          v-if="isAuthenticated"
          class="card-progress"
          :solved="set.solved_count"
          :total="set.problem_count"
        />
        <span v-else class="problem-count">
          {{ $t("m.Problem_Set_Problem_Count", { count: set.problem_count }) }}
        </span>
        <Icon type="chevron-right" class="card-arrow"></Icon>
      </router-link>
    </div>
  </main>
</template>

<script>
import { mapGetters } from "vuex"
import api from "@oj/api"
import ProblemSetProgress from "./ProblemSetProgress.vue"

export default {
  name: "ProblemSet",
  components: { ProblemSetProgress },
  data() {
    return {
      problemSets: [],
      loading: true,
    }
  },
  computed: {
    ...mapGetters(["isAuthenticated"]),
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
        const res = await api.getProblemSetList()
        this.problemSets = res.data.data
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

.card-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.set-card {
  display: flex;
  align-items: center;
  gap: 32px;
  min-height: 92px;
  padding: 22px 28px;
  color: inherit;
  background: #fff;
  border-radius: 18px;
  box-shadow:
    0 1px 2px rgba(20, 20, 40, 0.04),
    0 8px 24px rgba(20, 20, 40, 0.05);
  transition:
    box-shadow 0.2s,
    transform 0.2s;

  &:hover {
    transform: translateY(-1px);
    box-shadow:
      0 1px 2px rgba(20, 20, 40, 0.05),
      0 12px 32px rgba(91, 100, 237, 0.14);

    .card-arrow {
      color: #5b64ed;
      transform: translateX(3px);
    }
  }

  // 좁은 화면에서는 진행도를 제목 아래 줄로 내린다
  @media (max-width: 768px) {
    flex-wrap: wrap;
    gap: 14px;
    padding: 18px;
  }
}

.card-text {
  flex: 1;
  min-width: 0;

  h2 {
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: #191f28;
  }

  p {
    margin-top: 6px;
    font-size: 14px;
    color: #8b95a1;
  }

  h2,
  p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  @media (max-width: 768px) {
    flex-basis: calc(100% - 30px);
  }
}

.card-progress {
  flex: 0 0 280px;

  // 숫자 자릿수가 달라도 게이지 길이가 카드마다 같도록 폭을 고정한다
  /deep/ .progress-text {
    min-width: 48px;
    text-align: right;
  }

  @media (max-width: 768px) {
    order: 1;
    flex: 1 0 100%;
  }
}

.problem-count {
  flex-shrink: 0;
  font-size: 14px;
  font-weight: 500;
  color: #8b95a1;
}

.card-arrow {
  flex-shrink: 0;
  font-size: 14px;
  color: #c4c9d4;
  transition:
    color 0.2s,
    transform 0.2s;
}
</style>
