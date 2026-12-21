<template>
  <div class="view">
    <Panel :title="$t('m.Realtime_Status')">
      <div slot="header">
        <span class="updated" :class="{ warn: failed || paused }">{{
          statusText
        }}</span>
      </div>

      <div class="group" v-for="group in summaryGroups" :key="group.title">
        <p class="group-title">{{ group.title }}</p>
        <div class="stat-row">
          <div class="stat-card" v-for="card in group.cards" :key="card.label">
            <p class="stat-value">{{ card.value }}</p>
            <p class="stat-label">{{ card.label }}</p>
            <p class="stat-note">{{ card.note }}</p>
          </div>
        </div>
      </div>
    </Panel>

    <Panel
      :title="
        $t('m.Realtime_Timeline', {
          minutes: s.minutes.timeline,
          bucket: s.minutes.bucket,
        })
      "
    >
      <ECharts
        :option="timelineOption"
        autoresize
        style="width: 100%; height: 240px"
      />
    </Panel>

    <Panel :title="$t('m.Realtime_Results', { minutes: s.minutes.recent })">
      <p v-if="!s.submissions.by_result.length" class="empty">
        {{ $t("m.Realtime_Empty") }}
      </p>
      <span
        v-for="r in s.submissions.by_result"
        :key="r.result"
        class="result-chip"
        :style="resultStyle(r.result)"
        >{{ resultName(r.result) }} <b>{{ r.count }}</b></span
      >
    </Panel>

    <Panel :title="$t('m.Realtime_Stuck', { minutes: s.minutes.stuck })">
      <el-table
        :data="s.stuck_problems"
        border
        :empty-text="$t('m.Realtime_Empty')"
      >
        <el-table-column
          :label="$t('m.Realtime_Problem')"
          show-overflow-tooltip
        >
          <template slot-scope="scope">
            <el-tag
              v-if="scope.row.contest_id"
              size="mini"
              class="contest-tag"
              >{{ $t("m.AI_Hint_Contest_Title") }}</el-tag
            >
            {{ scope.row.display_id }} {{ scope.row.title }}
          </template>
        </el-table-column>
        <el-table-column
          prop="wrong"
          :label="$t('m.Realtime_Wrong')"
          width="90"
        />
        <el-table-column
          prop="accepted"
          :label="$t('m.Realtime_Accepted')"
          width="90"
        />
        <el-table-column
          prop="submissions"
          :label="$t('m.Realtime_Submissions')"
          width="90"
        />
        <el-table-column
          prop="users"
          :label="$t('m.Realtime_Users')"
          width="90"
        />
        <el-table-column
          prop="ai_questions"
          :label="$t('m.Realtime_AI_Questions')"
          width="100"
        />
      </el-table>
    </Panel>

    <Panel v-if="s.contests.length" :title="$t('m.Realtime_Contests')">
      <el-table :data="s.contests" border>
        <el-table-column
          prop="title"
          :label="$t('m.AI_Hint_Contest_Title')"
          show-overflow-tooltip
        />
        <el-table-column :label="$t('m.Realtime_End_Time')" width="120">
          <template slot-scope="scope">{{
            clock(scope.row.end_time)
          }}</template>
        </el-table-column>
        <el-table-column
          prop="submissions"
          :label="
            $t('m.Realtime_Recent_Submissions', { minutes: s.minutes.recent })
          "
          width="140"
        />
        <el-table-column
          prop="users"
          :label="$t('m.Realtime_Users')"
          width="90"
        />
      </el-table>
    </Panel>

    <Panel :title="$t('m.Realtime_Judge_Servers')">
      <el-table
        :data="s.judge.servers"
        border
        :empty-text="$t('m.Realtime_Empty')"
      >
        <el-table-column
          prop="hostname"
          :label="$t('m.JudgeServer_Table_Hostname')"
        />
        <el-table-column :label="$t('m.JudgeServer_Table_Status')" width="110">
          <template slot-scope="scope">
            <el-tag
              :type="scope.row.status === 'normal' ? 'success' : 'danger'"
              size="small"
            >
              {{ scope.row.status === "normal" ? "Normal" : "Abnormal" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          :label="$t('m.JudgeServer_Table_CPU_Usage')"
          width="120"
        >
          <template slot-scope="scope">{{ scope.row.cpu_usage }}%</template>
        </el-table-column>
        <el-table-column
          :label="$t('m.JudgeServer_Table_Memory_Usage')"
          width="130"
        >
          <template slot-scope="scope">{{ scope.row.memory_usage }}%</template>
        </el-table-column>
        <el-table-column
          prop="task_number"
          :label="$t('m.Realtime_Tasks')"
          width="110"
        />
      </el-table>
    </Panel>
  </div>
</template>

<script>
import api from "../../api.js"
import { JUDGE_STATUS } from "@/utils/constants"

const REFRESH_MS = 15000

const EMPTY = {
  generated_at: "",
  minutes: { recent: 10, stuck: 30, timeline: 60, bucket: 5 },
  submissions: {
    count: 0,
    users: 0,
    accepted: 0,
    unfinished: 0,
    by_result: [],
    by_language: [],
  },
  ai: { questions: 0, users: 0, practice: 0, contest: 0 },
  online: { now: 0, minutes: 5 },
  timeline: { submissions: [], ai_questions: [], online_users: [] },
  stuck_problems: [],
  judge: { waiting: 0, servers: [] },
  contests: [],
  accounts: { signups_today: 0, logins_today: 0 },
}

export default {
  name: "RealtimeStatus",
  data() {
    return {
      s: JSON.parse(JSON.stringify(EMPTY)),
      timer: null,
      requestSeq: 0,
      failed: false,
      paused: false,
    }
  },
  mounted() {
    document.addEventListener("visibilitychange", this.onVisibility)
    this.start()
  },
  beforeDestroy() {
    document.removeEventListener("visibilitychange", this.onVisibility)
    clearInterval(this.timer)
  },
  computed: {
    statusText() {
      if (this.paused) return this.$t("m.Realtime_Paused")
      if (this.failed) return this.$t("m.Realtime_Failed")
      if (!this.s.generated_at) return ""
      return this.$t("m.Realtime_Updated_At", {
        time: this.clock(this.s.generated_at, true),
      })
    },
    summaryGroups() {
      const sub = this.s.submissions
      const ai = this.s.ai
      const done = sub.count - sub.unfinished
      return [
        {
          title: this.$t("m.Realtime_Recent", {
            minutes: this.s.minutes.recent,
          }),
          cards: [
            {
              label: this.$t("m.Realtime_Submissions"),
              value: sub.count,
              note: "",
            },
            {
              label: this.$t("m.Realtime_Submitters"),
              value: sub.users,
              note: "",
            },
            {
              label: this.$t("m.Realtime_Accept_Rate"),
              value: done ? Math.round((100 * sub.accepted) / done) + "%" : "-",
              note: done
                ? this.$t("m.Realtime_Accept_Rate_Note", {
                    done,
                    accepted: sub.accepted,
                  })
                : "",
            },
            {
              label: this.$t("m.Realtime_Waiting"),
              value: this.s.judge.waiting,
              note: sub.unfinished
                ? this.$t("m.Realtime_Waiting_Note", { count: sub.unfinished })
                : "",
            },
            {
              label: this.$t("m.Realtime_AI_Questions"),
              value: ai.questions,
              note: ai.questions
                ? this.$t("m.Realtime_AI_Questions_Note", {
                    practice: ai.practice,
                    contest: ai.contest,
                  })
                : "",
            },
            {
              label: this.$t("m.Realtime_AI_Users"),
              value: ai.users,
              note: "",
            },
          ],
        },
        {
          title: this.$t("m.Realtime_Access"),
          cards: [
            {
              label: this.$t("m.Realtime_Online"),
              value: this.s.online.now,
              note: this.$t("m.Realtime_Online_Note", {
                minutes: this.s.online.minutes,
              }),
            },
            {
              label: this.$t("m.Realtime_Logins"),
              value: this.s.accounts.logins_today,
              note: "",
            },
            {
              label: this.$t("m.Realtime_Signups"),
              value: this.s.accounts.signups_today,
              note: "",
            },
          ],
        },
      ]
    },
    timelineOption() {
      const { bucket } = this.s.minutes
      const n = this.s.timeline.submissions.length
      const end = this.s.generated_at
        ? new Date(this.s.generated_at).getTime()
        : Date.now()
      // 각 칸의 시작 시각을 라벨로 쓴다. 마지막 칸이 지금을 포함한다
      const labels = Array.from({ length: n }, (_, i) =>
        this.clock(new Date(end - (n - i) * bucket * 60000)),
      )
      const subLabel = this.$t("m.Realtime_Submissions")
      const aiLabel = this.$t("m.Realtime_AI_Questions")
      const onlineLabel = this.$t("m.Realtime_Online_Series")
      return {
        tooltip: { trigger: "axis" },
        legend: { data: [subLabel, aiLabel, onlineLabel] },
        grid: { left: 40, right: 20, top: 36, bottom: 28 },
        xAxis: { type: "category", data: labels },
        yAxis: { type: "value", minInterval: 1 },
        series: [
          {
            name: subLabel,
            type: "bar",
            data: this.s.timeline.submissions.map((v, i) =>
              i === n - 1 ? { value: v, itemStyle: { opacity: 0.45 } } : v,
            ),
            itemStyle: { color: "#409eff" },
          },
          {
            name: aiLabel,
            type: "line",
            smooth: true,
            data: this.s.timeline.ai_questions,
            itemStyle: { color: "#e6a23c" },
          },
          {
            name: onlineLabel,
            type: "line",
            smooth: true,
            data: this.s.timeline.online_users,
            itemStyle: { color: "#67c23a" },
          },
        ],
      }
    },
  },
  methods: {
    start() {
      clearInterval(this.timer)
      this.fetch()
      this.timer = setInterval(this.fetch, REFRESH_MS)
    },
    // 다른 탭을 보고 있을 때는 묻지 않는다. 띄워 두기만 한 탭이 계속 요청하지 않게 한다
    onVisibility() {
      this.paused = document.hidden
      if (document.hidden) {
        clearInterval(this.timer)
      } else {
        this.start()
      }
    },
    fetch() {
      // 느린 응답이 나중에 도착해 최신 값을 덮어쓰지 않도록 마지막 요청만 반영한다
      const seq = ++this.requestSeq
      api
        .getRealtimeStatus()
        .then((res) => {
          if (seq !== this.requestSeq) return
          this.s = res.data.data
          this.failed = false
        })
        .catch(() => {
          if (seq !== this.requestSeq) return
          this.failed = true
        })
    },
    clock(value, withSeconds = false) {
      return new Date(value).toLocaleTimeString("ko-KR", {
        hour: "2-digit",
        minute: "2-digit",
        second: withSeconds ? "2-digit" : undefined,
        hour12: false,
      })
    },
    resultName(code) {
      return (JUDGE_STATUS[code] || {}).name || code
    },
    resultStyle(code) {
      const status = JUDGE_STATUS[code] || {}
      return {
        background: status.color || "#eef1f5",
        color: status.textColor || "#4a4a4a",
      }
    },
  },
}
</script>

<style scoped lang="less">
.group + .group {
  margin-top: 16px;
}

.group-title {
  margin: 0 0 8px;
  color: #5c6773;
  font-weight: 700;
  font-size: 14px;
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.stat-card {
  flex: 1 1 150px;
  padding: 12px;
  border: 1px solid #eeeeee;
  border-radius: 4px;
  text-align: center;
}

.stat-value {
  font-size: 22px;
  font-weight: 700;
  color: #409eff;
  margin: 0;
  font-variant-numeric: tabular-nums;
}

.stat-label {
  margin: 4px 0 0;
  color: #5c6773;
  font-size: 13px;
}

.stat-note {
  margin: 2px 0 0;
  color: #999999;
  font-size: 11px;
  min-height: 14px;
}

.updated {
  font-size: 12px;
  color: #909399;

  &.warn {
    color: #e6a23c;
  }
}

.result-chip {
  display: inline-block;
  margin: 0 8px 8px 0;
  padding: 4px 10px;
  border-radius: 4px;
  font-size: 13px;

  b {
    margin-left: 4px;
    font-variant-numeric: tabular-nums;
  }
}

.contest-tag {
  margin-right: 4px;
}

.empty {
  margin: 0;
  color: #999999;
  font-size: 12px;
}
</style>
