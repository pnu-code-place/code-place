<template>
  <div class="progress">
    <div
      class="progress-track"
      role="progressbar"
      aria-label="진행도"
      aria-valuemin="0"
      :aria-valuemax="problems.length"
      :aria-valuenow="solvedCount"
    >
      <div class="progress-fill" :style="{ width: percent + '%' }"></div>
    </div>
    <span class="progress-text">
      {{ solvedCount }} / {{ problems.length }}
    </span>
  </div>
</template>

<script>
export default {
  name: "ProblemSetProgress",
  props: {
    problems: {
      type: Array,
      required: true,
    },
  },
  computed: {
    solvedCount() {
      return this.problems.filter((problem) => problem.my_status === 0).length
    },
    percent() {
      if (!this.problems.length) return 0
      return (this.solvedCount / this.problems.length) * 100
    },
  },
}
</script>

<style scoped lang="less">
.progress {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 18px 0 12px;
}

.progress-track {
  flex: 1;
  height: 10px;
  overflow: hidden;
  border-radius: 999px;
  background: #eef0f5;
}

.progress-fill {
  height: 100%;
  border-radius: 999px;
  background: #5b64ed;
  transition: width 0.3s ease;
}

.progress-text {
  font-size: 13px;
  font-weight: 700;
  color: #59596b;
  white-space: nowrap;
}
</style>
