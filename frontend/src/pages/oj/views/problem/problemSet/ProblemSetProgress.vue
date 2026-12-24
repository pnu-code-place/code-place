<template>
  <div class="progress" :class="{ large, done }">
    <div class="progress-bar">
      <div
        class="progress-track"
        role="progressbar"
        :aria-label="$t('m.Problem_Set_Progress')"
        aria-valuemin="0"
        :aria-valuemax="total"
        :aria-valuenow="solved"
      >
        <div class="progress-fill" :style="{ width: shownPercent + '%' }"></div>
      </div>
    </div>
    <span class="progress-text">
      <strong>{{ solved }}</strong> / {{ total }}
    </span>
  </div>
</template>

<script>
export default {
  name: "ProblemSetProgress",
  props: {
    solved: {
      type: Number,
      default: 0,
    },
    total: {
      type: Number,
      default: 0,
    },
    large: {
      type: Boolean,
      default: false,
    },
  },
  data() {
    return {
      ready: false,
    }
  },
  mounted() {
    requestAnimationFrame(() => {
      this.ready = true
    })
  },
  computed: {
    shownPercent() {
      return this.ready ? this.percent : 0
    },
    done() {
      return this.total > 0 && this.solved >= this.total
    },
    percent() {
      if (!this.total) return 0
      return (this.solved / this.total) * 100
    },
  },
}
</script>

<style scoped lang="less">
.progress {
  display: flex;
  align-items: center;
  gap: 12px;
}

.progress-bar {
  position: relative;
  flex: 1;
  min-width: 0;
}

.progress-track {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #f0f1f5;
}

.progress-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #8a91ff, #5b64ed);
  transition: width 0.8s cubic-bezier(0.22, 1, 0.36, 1);
}

.progress-text {
  font-size: 14px;
  font-weight: 500;
  color: #8b95a1;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;

  strong {
    font-weight: 700;
    color: #333d4b;
  }
}

.progress.done {
  .progress-fill {
    background: linear-gradient(90deg, #3ddc97, #00c471);
  }

  .progress-text strong {
    color: #00a661;
  }
}

.progress.large {
  gap: 14px;

  .progress-track {
    height: 10px;
  }

  .progress-text {
    font-size: 15px;
  }
}
</style>
