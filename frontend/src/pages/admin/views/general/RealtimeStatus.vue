<template>
  <div class="view">
    <Panel :title="$t('m.Realtime_Status')">
      <div slot="header">
        <span class="updated" :class="{ warn: failed || paused }">{{
          statusText
        }}</span>
        <el-button
          v-if="stopped && !paused"
          class="resume"
          size="mini"
          type="primary"
          plain
          @click="start"
          >{{ $t("m.Realtime_Resume") }}</el-button
        >
      </div>

      <!-- 문제가 있을 때만 눈에 띄게, 없으면 한 줄로 정상만 알린다 -->
      <div class="alerts">
        <el-tag
          v-for="alert in alerts"
          :key="alert.text"
          :type="alert.type"
          :title="alert.title"
          effect="dark"
          size="medium"
        >
          <i :class="alert.icon"></i> {{ alert.text }}
        </el-tag>
      </div>

      <div class="tiles">
        <div
          v-for="tile in tiles"
          :key="tile.key"
          class="tile"
          :class="{ selectable: tile.series, selected: selected === tile.key }"
          :role="tile.series ? 'button' : null"
          :tabindex="tile.series ? 0 : null"
          :aria-pressed="tile.series ? String(selected === tile.key) : null"
          @click="toggle(tile)"
          @keydown.enter="toggle(tile)"
        >
          <p class="tile-label">
            {{ tile.label }}
            <router-link
              v-if="tile.link"
              :to="tile.link"
              class="tile-link"
              @click.native.stop
              >{{ $t("m.Realtime_More") }} <i class="el-icon-arrow-right"></i
            ></router-link>
          </p>
          <p class="tile-value" :class="tile.level">
            {{ tile.value }}
            <span
              v-if="tile.delta"
              class="delta"
              :class="tile.delta > 0 ? 'up' : 'down'"
              :title="$t('m.Realtime_Delta_Title')"
              ><i
                :class="
                  tile.delta > 0 ? 'el-icon-caret-top' : 'el-icon-caret-bottom'
                "
              ></i
              >{{ Math.abs(tile.delta) }}{{ tile.deltaUnit }}</span
            >
            <span v-if="tile.level" class="level-tag"
              ><i class="el-icon-warning"></i> {{ levelText(tile.level) }}</span
            >
          </p>
          <p class="tile-sub">{{ tile.sub }}</p>
          <ECharts
            v-if="tile.series"
            class="spark"
            :option="sparkOption(tile.series, tile.unit)"
            autoresize
          />
          <div v-else class="spark meter-row">
            <span class="meter"
              ><i :style="{ width: tile.meter + '%' }"></i
            ></span>
          </div>
        </div>
      </div>
      <div v-if="selectedTile" class="detail">
        <p class="detail-title">
          {{ selectedTile.label }}
          <span>{{
            $t("m.Realtime_Detail_Range", {
              timeline: s.minutes.timeline,
              bucket: s.minutes.bucket,
            })
          }}</span>
          <i
            class="el-icon-close"
            role="button"
            tabindex="0"
            @click="selected = null"
            @keydown.enter="selected = null"
          ></i>
        </p>
        <ECharts
          :option="detailOption(selectedTile)"
          autoresize
          class="detail-chart"
        />
      </div>
      <p class="caption">
        {{
          $t("m.Realtime_Trend_Caption", {
            recent: s.minutes.recent,
            online: s.online.minutes,
            timeline: s.minutes.timeline,
            bucket: s.minutes.bucket,
          })
        }}
      </p>
    </Panel>

    <el-row :gutter="20">
      <el-col :xs="24" :md="14">
        <Panel :title="$t('m.Realtime_Stuck', { minutes: s.minutes.stuck })">
          <el-table
            :data="s.stuck_problems"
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
              :label="$t('m.Realtime_Wrong_Of_Total')"
              width="190"
            >
              <template slot-scope="scope">
                <div class="cell-bar">
                  <span class="cell-bar-track">
                    <i
                      :style="{
                        width:
                          pct(scope.row.wrong, scope.row.submissions) + '%',
                      }"
                    ></i>
                  </span>
                  <b>{{ scope.row.wrong }} / {{ scope.row.submissions }}</b>
                </div>
              </template>
            </el-table-column>
            <el-table-column
              prop="users"
              :label="$t('m.Realtime_Users')"
              width="90"
            />
            <el-table-column
              prop="ai_questions"
              :label="$t('m.Realtime_AI')"
              width="80"
            />
          </el-table>
        </Panel>
      </el-col>

      <el-col :xs="24" :md="10">
        <Panel :title="$t('m.Realtime_Results', { minutes: s.minutes.recent })">
          <p v-if="!resultBars.length" class="empty">
            {{ $t("m.Realtime_Empty") }}
          </p>
          <div class="bar-row" v-for="r in resultBars" :key="r.result">
            <span class="bar-name">{{ r.name }}</span>
            <span class="bar-track">
              <i
                :class="{ accent: r.result === 0 }"
                :style="{ width: r.width + '%' }"
              ></i>
            </span>
            <b class="bar-value">{{ r.count }}</b>
            <span class="bar-share">{{ r.share }}%</span>
          </div>
        </Panel>

        <Panel v-if="s.contests.length" :title="$t('m.Realtime_Contests')">
          <div class="contest" v-for="c in s.contests" :key="c.id">
            <p class="contest-title">{{ c.title }}</p>
            <p class="contest-sub">
              {{
                $t("m.Realtime_Contest_Row", {
                  end: clock(c.end_time),
                  minutes: s.minutes.recent,
                  submissions: c.submissions,
                  users: c.users,
                })
              }}
            </p>
          </div>
        </Panel>

        <Panel :title="$t('m.Realtime_Judge_Servers')">
          <router-link slot="header" to="/judge-server" class="detail-link">{{
            $t("m.Realtime_Judge_Detail")
          }}</router-link>
          <p class="judge-summary">
            {{
              $t("m.Realtime_Judge_Summary", {
                normal: normalServers.length,
                total: s.judge.servers.length,
                tasks: runningTasks,
              })
            }}
          </p>
          <p class="judge-down" v-for="srv in downServers" :key="srv.hostname">
            <i class="el-icon-warning"></i> {{ srv.hostname }}
          </p>
        </Panel>
      </el-col>
    </el-row>

    <Panel :title="$t('m.Realtime_Infra')">
      <a
        v-if="infra.grafana_url"
        slot="header"
        :href="infra.grafana_url"
        target="_blank"
        rel="noopener"
        class="detail-link"
        >{{ $t("m.Realtime_Infra_Grafana") }}</a
      >
      <p v-if="!infra.available" class="empty">{{ infraUnavailableText }}</p>
      <el-row v-else :gutter="24">
        <el-col :xs="24" :md="8">
          <p class="infra-title">{{ $t("m.Realtime_Infra_Services") }}</p>
          <div class="svc" v-for="w in infra.workloads" :key="w.name">
            <i
              :class="w.ok ? 'el-icon-circle-check ok' : 'el-icon-warning bad'"
            ></i>
            <span class="svc-name">{{ w.name }}</span>
            <b :class="{ bad: !w.ok }">{{ w.ready }} / {{ w.desired }}</b>
            <span v-if="w.restarts_1h" class="svc-restart">{{
              $t("m.Realtime_Infra_Restarts", { count: w.restarts_1h })
            }}</span>
          </div>
        </el-col>
        <el-col :xs="24" :md="8">
          <p class="infra-title">{{ $t("m.Realtime_Infra_Nodes") }}</p>
          <div class="node" v-for="node in infra.nodes" :key="node.name">
            <p class="node-name">{{ node.name }}</p>
            <div class="usage" v-for="u in nodeUsage(node)" :key="u.label">
              <span class="usage-label">{{ u.label }}</span>
              <span class="usage-track"
                ><i
                  :style="{
                    width: u.percent + '%',
                    background: levelColor(u.percent),
                  }"
                ></i
              ></span>
              <b>{{ u.percent }}%</b>
            </div>
          </div>
        </el-col>
        <el-col :xs="24" :md="8">
          <p class="infra-title">{{ $t("m.Realtime_Infra_Storage") }}</p>
          <div class="usage" v-for="v in infra.storage.volumes" :key="v.name">
            <span class="usage-label wide" :title="v.name">{{ v.name }}</span>
            <span class="usage-track"
              ><i
                :style="{
                  width: v.percent + '%',
                  background: levelColor(v.percent),
                }"
              ></i
            ></span>
            <b>{{ v.percent }}%</b>
          </div>
          <p class="store-line">
            {{ $t("m.Realtime_Infra_DB_Size") }}
            <b>{{ bytes(infra.storage.db_bytes) }}</b>
          </p>
          <p class="store-line">
            {{ $t("m.Realtime_Infra_Redis") }}
            <b>{{ bytes(infra.storage.redis_used_bytes) }}</b>
            /
            {{
              infra.storage.redis_max_bytes
                ? bytes(infra.storage.redis_max_bytes)
                : $t("m.Realtime_Infra_No_Limit")
            }}
          </p>
        </el-col>
      </el-row>
    </Panel>
  </div>
</template>

<script>
import api from "../../api.js"
import { JUDGE_STATUS } from "@/utils/constants"

const REFRESH_MS = 15000
// 띄워 두기만 한 화면이 계속 요청하지 않도록 자동 갱신은 1분 뒤 멈춘다
const AUTO_REFRESH_MS = 60000
const UNFINISHED = [6, 7]
// 채점 소요 시간 기준(초). shortcut: 임의로 정한 값이다. 운영 분포를 본 뒤 조정한다
const JUDGE_WARNING_SECONDS = 5
const JUDGE_DANGER_SECONDS = 10
const LEVEL_COLOR = { warning: "#e6a23c", danger: "#f56c6c" }
const MAX_ALERT_CHIPS = 5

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
  timeline: {
    submissions: [],
    ai_questions: [],
    online_users: [],
    judge_seconds: [],
  },
  stuck_problems: [],
  judge: {
    waiting: 0,
    servers: [],
    turnaround: { median: null, max: null },
  },
  contests: [],
  accounts: { signups_today: 0, logins_today: 0 },
  infra: { available: false, reason: "", grafana_url: "" },
}

const EMPTY_INFRA = {
  alerts: [],
  workloads: [],
  nodes: [],
  storage: {
    volumes: [],
    db_bytes: null,
    redis_used_bytes: null,
    redis_max_bytes: null,
  },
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
      stopped: false,
      selected: null,
      prev: null,
      compareNext: false,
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
      return this.$t(
        this.stopped ? "m.Realtime_Stopped" : "m.Realtime_Updated_At",
        { time: this.clock(this.s.generated_at, true) },
      )
    },
    infra() {
      return { ...EMPTY_INFRA, ...this.s.infra }
    },
    infraUnavailableText() {
      if (!this.s.generated_at) return ""
      return this.infra.reason === "not_in_cluster"
        ? this.$t("m.Realtime_Infra_Not_In_Cluster")
        : this.$t("m.Realtime_Infra_Unreachable")
    },
    judgeLevel() {
      const median = this.s.judge.turnaround.median
      if (median === null || median === undefined) return null
      if (median >= JUDGE_DANGER_SECONDS) return "danger"
      if (median >= JUDGE_WARNING_SECONDS) return "warning"
      return null
    },
    selectedTile() {
      return this.tiles.find((t) => t.key === this.selected && t.series)
    },
    normalServers() {
      return this.s.judge.servers.filter((srv) => srv.status === "normal")
    },
    downServers() {
      return this.s.judge.servers.filter((srv) => srv.status !== "normal")
    },
    runningTasks() {
      return this.s.judge.servers.reduce((sum, srv) => sum + srv.task_number, 0)
    },
    alerts() {
      const list = []
      if (this.s.judge.waiting) {
        list.push({
          type: "warning",
          icon: "el-icon-time",
          text: this.$t("m.Realtime_Waiting", { count: this.s.judge.waiting }),
        })
      }
      if (
        this.s.infra.available === false &&
        this.s.infra.reason === "prometheus_unreachable"
      ) {
        list.push({
          type: "info",
          icon: "el-icon-warning-outline",
          text: this.$t("m.Realtime_Infra_Unreachable"),
        })
      }
      if (this.judgeLevel === "danger") {
        list.push({
          type: "warning",
          icon: "el-icon-time",
          text: this.$t("m.Realtime_Judge_Slow", {
            seconds: this.seconds(this.s.judge.turnaround.median),
          }),
        })
      }
      if (this.downServers.length) {
        list.push({
          type: "danger",
          icon: "el-icon-warning",
          text: this.$t("m.Realtime_Judge_Down", {
            count: this.downServers.length,
          }),
        })
      }
      if (this.infra.available && this.infra.alerts === null) {
        list.push({
          type: "info",
          icon: "el-icon-warning-outline",
          text: this.$t("m.Realtime_Alerts_Unreachable"),
        })
      }
      // 같은 경보가 여러 대상에서 울리면 하나로 묶고, 위험한 것부터 몇 개만 보인다
      const groups = {}
      ;(this.infra.alerts || []).forEach((alert) => {
        const g = groups[alert.name] || {
          name: alert.name,
          count: 0,
          danger: false,
          summary: alert.summary,
        }
        g.count += 1
        g.danger =
          g.danger || alert.priority === "P0" || alert.severity === "critical"
        groups[alert.name] = g
      })
      const sorted = Object.values(groups).sort(
        (a, b) => b.danger - a.danger || a.name.localeCompare(b.name),
      )
      sorted.slice(0, MAX_ALERT_CHIPS).forEach((g) => {
        list.push({
          type: g.danger ? "danger" : "warning",
          icon: "el-icon-bell",
          title: g.summary,
          text:
            this.$t("m.Realtime_Alert", { name: g.name }) +
            (g.count > 1 ? ` (${g.count})` : ""),
        })
      })
      const rest = sorted.slice(MAX_ALERT_CHIPS)
      if (rest.length) {
        list.push({
          type: "info",
          icon: "el-icon-more",
          title: rest.map((g) => g.name).join(", "),
          text: this.$t("m.Realtime_Alert_More", { count: rest.length }),
        })
      }
      if (!list.length && this.s.generated_at) {
        list.push({
          type: "success",
          icon: "el-icon-circle-check",
          text: this.$t("m.Realtime_All_Normal"),
        })
      }
      return list
    },
    tiles() {
      const sub = this.s.submissions
      const ai = this.s.ai
      const done = sub.count - sub.unfinished
      const turnaround = this.s.judge.turnaround
      const now = this.numbers(this.s)
      const before = this.prev ? this.numbers(this.prev) : {}
      const delta = (key) =>
        now[key] == null || before[key] == null
          ? null
          : Math.round((now[key] - before[key]) * 10) / 10
      return [
        {
          key: "online",
          label: this.$t("m.Realtime_Online"),
          value: this.s.online.now,
          delta: delta("online"),
          sub: this.$t("m.Realtime_Online_Sub", {
            logins: this.s.accounts.logins_today,
            signups: this.s.accounts.signups_today,
          }),
          series: this.s.timeline.online_users,
        },
        {
          key: "submissions",
          label: this.$t("m.Realtime_Submissions"),
          value: sub.count,
          delta: delta("submissions"),
          sub: this.$t("m.Realtime_Submissions_Sub", { users: sub.users }),
          series: this.s.timeline.submissions,
          bar: true,
        },
        {
          key: "accept",
          label: this.$t("m.Realtime_Accept_Rate"),
          value: done ? this.pct(sub.accepted, done) + "%" : "-",
          meter: this.pct(sub.accepted, done),
          delta: delta("accept"),
          deltaUnit: "%p",
          sub: done
            ? this.$t("m.Realtime_Accept_Rate_Sub", {
                done,
                accepted: sub.accepted,
              })
            : "",
        },
        {
          key: "judge",
          label: this.$t("m.Realtime_Judge_Time"),
          value: this.seconds(turnaround.median),
          delta: delta("judge"),
          deltaUnit: this.$t("m.Realtime_Seconds_Unit"),
          sub:
            turnaround.max === null
              ? ""
              : this.$t("m.Realtime_Judge_Time_Sub", {
                  max: this.seconds(turnaround.max),
                }),
          series: this.s.timeline.judge_seconds,
          unit: this.$t("m.Realtime_Seconds_Unit"),
          level: this.judgeLevel,
          thresholds: [JUDGE_WARNING_SECONDS, JUDGE_DANGER_SECONDS],
        },
        {
          key: "ai",
          label: this.$t("m.Realtime_AI_Questions"),
          value: ai.questions,
          delta: delta("ai"),
          sub: this.$t("m.Realtime_AI_Questions_Sub", {
            users: ai.users,
            practice: ai.practice,
            contest: ai.contest,
          }),
          series: this.s.timeline.ai_questions,
          link: "/ai-hint-stats",
          bar: true,
        },
      ]
    },
    // 채점 중인 제출은 결과가 아직 없으므로 막대에서 뺀다
    resultBars() {
      const rows = this.s.submissions.by_result.filter(
        (r) => !UNFINISHED.includes(r.result),
      )
      const total = rows.reduce((sum, r) => sum + r.count, 0)
      const max = Math.max(...rows.map((r) => r.count), 1)
      return rows.map((r) => ({
        result: r.result,
        name: (JUDGE_STATUS[r.result] || {}).name || r.result,
        count: r.count,
        width: this.pct(r.count, max),
        share: this.pct(r.count, total),
      }))
    },
    // 각 칸은 그 시각부터 5분. 마지막 칸이 지금까지의 5분이다
    sparkLabels() {
      const { bucket } = this.s.minutes
      const n = this.s.timeline.submissions.length
      const end = this.s.generated_at
        ? new Date(this.s.generated_at).getTime()
        : Date.now()
      return Array.from({ length: n }, (_, i) =>
        this.clock(new Date(end - (n - i) * bucket * 60000)),
      )
    },
  },
  methods: {
    start() {
      clearInterval(this.timer)
      this.stopped = false
      // 다시 시작한 직후 첫 응답은 직전 값이 15초 전 것이 아니므로 비교하지 않는다
      this.compareNext = false
      this.fetch()
      let left = AUTO_REFRESH_MS / REFRESH_MS
      this.timer = setInterval(() => {
        if (--left > 0) return this.fetch()
        clearInterval(this.timer)
        this.stopped = true
      }, REFRESH_MS)
    },
    // 다른 탭을 보고 있을 때는 묻지 않는다. 자동 갱신이 이미 멈췄으면 돌아와도 다시 시작하지 않는다
    onVisibility() {
      this.paused = document.hidden
      if (document.hidden) {
        clearInterval(this.timer)
      } else if (!this.stopped) {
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
          this.prev = this.compareNext ? this.s : null
          this.compareNext = true
          this.s = res.data.data
          this.failed = false
        })
        .catch(() => {
          if (seq !== this.requestSeq) return
          this.compareNext = false
          this.failed = true
        })
    },
    // 카드 값 중 15초 전과 비교할 숫자. 비교할 수 없으면 null
    numbers(s) {
      const sub = s.submissions
      const done = sub.count - sub.unfinished
      return {
        online: s.online.now,
        submissions: sub.count,
        accept: done ? this.pct(sub.accepted, done) : null,
        judge: s.judge.turnaround.median,
        ai: s.ai.questions,
      }
    },
    toggle(tile) {
      if (!tile.series) return
      this.selected = this.selected === tile.key ? null : tile.key
    },
    levelText(level) {
      return this.$t(
        level === "danger"
          ? "m.Realtime_Level_Danger"
          : "m.Realtime_Level_Warning",
      )
    },
    // 카드를 누르면 펼쳐지는 큰 그래프. 축과 눈금, 기준선이 있다
    detailOption(tile) {
      const unit = tile.unit || ""
      const minutes = this.s.minutes.bucket
      const series = {
        type: tile.bar ? "bar" : "line",
        data: tile.series,
        barMaxWidth: 28,
        symbolSize: 6,
        lineStyle: { width: 2 },
        itemStyle: { color: "#409eff", borderRadius: [4, 4, 0, 0] },
      }
      if (tile.thresholds) {
        series.markLine = {
          silent: true,
          symbol: "none",
          label: { formatter: (p) => p.value + unit, color: "#606266" },
          data: tile.thresholds.map((value, i) => ({
            yAxis: value,
            lineStyle: {
              type: "solid",
              width: 1,
              color: i ? LEVEL_COLOR.danger : LEVEL_COLOR.warning,
            },
          })),
        }
      }
      return {
        grid: { left: 48, right: 48, top: 24, bottom: 28 },
        xAxis: {
          type: "category",
          data: this.sparkLabels,
          axisLine: { lineStyle: { color: "#dcdfe6" } },
          axisTick: { show: false },
          axisLabel: { color: "#909399" },
        },
        yAxis: {
          type: "value",
          min: 0,
          minInterval: tile.unit ? 0 : 1,
          // 기준선이 늘 보이도록 위험 기준보다 조금 높게 잡는다
          ...(tile.thresholds
            ? { max: (v) => Math.max(v.max, tile.thresholds[1] * 1.2) }
            : {}),
          splitLine: { lineStyle: { color: "#ebeef5" } },
          axisLabel: { color: "#909399", formatter: (v) => v + unit },
        },
        tooltip: {
          trigger: "axis",
          formatter: (p) =>
            `${this.$t("m.Realtime_Trend_Tip", {
              time: p[0].name,
              minutes,
            })}: <b>${typeof p[0].value === "number" ? p[0].value + unit : "-"}</b>`,
        },
        series: [series],
      }
    },
    nodeUsage(node) {
      return [
        { label: this.$t("m.Realtime_Infra_CPU"), percent: node.cpu },
        { label: this.$t("m.Realtime_Infra_Memory"), percent: node.memory },
        { label: this.$t("m.Realtime_Infra_Disk"), percent: node.disk },
      ]
    },
    // 사용률이 높을수록 경고색. 80% 주의, 90% 위험
    levelColor(percent) {
      if (percent >= 90) return LEVEL_COLOR.danger
      if (percent >= 80) return LEVEL_COLOR.warning
      return "#409eff"
    },
    bytes(value) {
      if (value === null || value === undefined) return "-"
      const units = ["B", "KB", "MB", "GB", "TB"]
      let v = value
      let i = 0
      while (v >= 1024 && i < units.length - 1) {
        v /= 1024
        i += 1
      }
      return `${v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`
    },
    seconds(value) {
      return value === null || value === undefined
        ? "-"
        : value + this.$t("m.Realtime_Seconds_Unit")
    },
    pct(part, whole) {
      return whole ? Math.round((100 * part) / whole) : 0
    },
    clock(value, withSeconds = false) {
      return new Date(value).toLocaleTimeString("ko-KR", {
        hour: "2-digit",
        minute: "2-digit",
        second: withSeconds ? "2-digit" : undefined,
        hour12: false,
      })
    },
    // 숫자 아래 작은 추이 그래프. 회색 선에 지금 칸만 강조한다
    sparkOption(series, unit = "") {
      const last = series.length - 1
      const minutes = this.s.minutes.bucket
      return {
        grid: { left: 4, right: 8, top: 8, bottom: 4 },
        xAxis: {
          type: "category",
          show: false,
          boundaryGap: false,
          data: this.sparkLabels,
        },
        yAxis: { type: "value", show: false, min: 0 },
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "line", lineStyle: { color: "#c0c4cc" } },
          formatter: (p) =>
            `${this.$t("m.Realtime_Trend_Tip", {
              time: p[0].name,
              minutes,
            })}: <b>${typeof p[0].value === "number" ? p[0].value + unit : "-"}</b>`,
        },
        series: [
          {
            type: "line",
            symbol: "none",
            lineStyle: { width: 2, color: "#a8abb2" },
            data: series.map((v, i) =>
              i === last
                ? {
                    value: v,
                    symbol: "circle",
                    symbolSize: 8,
                    itemStyle: { color: "#409eff" },
                  }
                : v,
            ),
          },
        ],
      }
    },
  },
}
</script>

<style scoped lang="less">
.updated {
  font-size: 12px;
  color: #909399;

  &.warn {
    color: #e6a23c;
  }
}

.resume {
  margin-left: 8px;
}

.alerts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  min-height: 28px;
  margin-bottom: 16px;
}

.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}

.tile {
  padding: 14px 16px 6px;
  border: 1px solid #ebeef5;
  border-radius: 6px;

  &.selectable {
    cursor: pointer;

    &:hover {
      border-color: #c6e2ff;
    }
  }

  &.selected {
    border-color: #409eff;
    box-shadow: 0 0 0 1px #409eff;
  }

  &:focus-visible {
    outline: 2px solid #409eff;
    outline-offset: 2px;
  }
}

.tile-label {
  display: flex;
  justify-content: space-between;
  margin: 0;
  color: #606266;
  font-size: 13px;
}

.tile-link {
  font-size: 12px;
}

.tile-value {
  margin: 4px 0 0;
  color: #303133;
  font-size: 32px;
  font-weight: 600;
  line-height: 1.2;

  &.warning {
    color: #e6a23c;
  }

  &.danger {
    color: #f56c6c;
  }
}

.delta {
  margin-left: 4px;
  font-size: 14px;
  font-weight: 600;
  vertical-align: middle;

  &.up {
    color: #f56c6c;
  }

  &.down {
    color: #409eff;
  }
}

.level-tag {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 600;
  vertical-align: middle;
}

.detail {
  margin-top: 12px;
  padding: 12px 16px 4px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
}

.detail-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  color: #303133;
  font-weight: 600;

  span {
    flex: 1;
    color: #909399;
    font-size: 12px;
    font-weight: normal;
  }

  i {
    cursor: pointer;
    color: #909399;
  }
}

.detail-chart {
  width: 100%;
  height: 240px;
}

.tile-sub {
  margin: 2px 0 0;
  color: #909399;
  font-size: 12px;
  min-height: 16px;
}

.spark {
  width: 100%;
  height: 52px;
}

.meter-row {
  display: flex;
  align-items: center;
}

.meter {
  flex: 1;
  height: 8px;
  border-radius: 4px;
  background: #ecf5ff;
  overflow: hidden;

  i {
    display: block;
    height: 100%;
    border-radius: 4px;
    background: #409eff;
  }
}

.caption {
  margin: 10px 0 0;
  color: #909399;
  font-size: 12px;
}

.contest-tag {
  margin-right: 4px;
}

.cell-bar {
  display: flex;
  align-items: center;
  gap: 8px;

  b {
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
}

.cell-bar-track {
  flex: 1;
  min-width: 40px;
  height: 8px;
  border-radius: 4px;
  background: #ecf5ff;
  overflow: hidden;

  i {
    display: block;
    height: 100%;
    border-radius: 4px;
    background: #409eff;
  }
}

.bar-row {
  display: grid;
  grid-template-columns: 150px 1fr 36px 40px;
  align-items: center;
  gap: 8px;
  padding: 5px 0;
  font-size: 13px;
}

.bar-name {
  color: #606266;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.bar-track {
  height: 10px;

  i {
    display: block;
    height: 100%;
    border-radius: 0 4px 4px 0;
    background: #c0c4cc;

    &.accent {
      background: #409eff;
    }
  }
}

.bar-value {
  text-align: right;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.bar-share {
  text-align: right;
  color: #909399;
  font-variant-numeric: tabular-nums;
}

.contest + .contest {
  margin-top: 10px;
}

.contest-title {
  margin: 0;
  color: #303133;
  font-weight: 600;
}

.contest-sub {
  margin: 2px 0 0;
  color: #909399;
  font-size: 12px;
}

.judge-summary {
  margin: 0;
  color: #606266;
}

.judge-down {
  margin: 6px 0 0;
  color: #f56c6c;
}

.detail-link {
  font-size: 12px;
}

.infra-title {
  margin: 0 0 8px;
  color: #303133;
  font-weight: 600;
}

.svc {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 3px 0;
  font-size: 13px;

  .ok {
    color: #67c23a;
  }

  .bad {
    color: #f56c6c;
  }

  b {
    font-variant-numeric: tabular-nums;
  }
}

.svc-name {
  flex: 1;
  color: #606266;
}

.svc-restart {
  color: #e6a23c;
  font-size: 12px;
}

.node + .node {
  margin-top: 10px;
}

.node-name {
  margin: 0 0 2px;
  color: #606266;
  font-size: 12px;
}

.usage {
  display: grid;
  grid-template-columns: 52px 1fr 40px;
  align-items: center;
  gap: 8px;
  padding: 3px 0;
  font-size: 13px;

  b {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
}

.usage-label {
  color: #909399;
  font-size: 12px;

  &.wide {
    width: 120px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.usage-track {
  height: 8px;
  border-radius: 4px;
  background: #ebeef5;
  overflow: hidden;

  i {
    display: block;
    height: 100%;
    border-radius: 4px;
  }
}

.store-line {
  margin: 8px 0 0;
  color: #606266;
  font-size: 13px;
}

.empty {
  margin: 0;
  color: #909399;
  font-size: 12px;
}
</style>
