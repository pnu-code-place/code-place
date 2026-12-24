<template>
  <div
    v-show="visible"
    class="editor-container"
    :class="{ 'result-only': resultOnly }"
  >
    <div
      class="panel-resize-handle"
      :class="{ 'is-active': isDragging }"
      @mousedown="startDrag"
    ></div>

    <div class="editor-bottom">
      <header v-if="resultOnly" class="run-panel-header">
        <span class="run-panel-title">실행 결과</span>
        <button
          type="button"
          class="run-panel-close"
          title="실행 결과 닫기"
          aria-label="실행 결과 닫기"
          @click="visible = false"
        >
          <i class="fas fa-times" aria-hidden="true"></i>
        </button>
      </header>
      <div v-else class="bottom-panel-tabs">
        <div class="tab-left">
          <span :class="{ active: tab === 'result' }" @click="tab = 'result'"
            >실행 결과</span
          >
          <span :class="{ active: tab === 'ai' }" @click="tab = 'ai'"
            >{{ $t("m.AI_Assistant") }}</span
          >
        </div>
        <div class="tab-right-group">
          <div class="tab-right" v-if="tab === 'ai'">
            <span class="hint-count" v-if="isAdminRole">
              남은 횟수 : 무제한 (관리자)
            </span>

            <span class="hint-count" v-else>
              남은 횟수 : 이 문제에서 {{ problemHintsRemaining }}/5 회 더 가능
            </span>

            <button
              class="hint-btn"
              @click="requestHint"
              :disabled="isLoading || hintsExhausted"
            >
              {{
                isLoading
                  ? $t("m.AI_Assistant_Thinking")
                  : hintsExhausted
                    ? $t("m.AI_Assistant_Exhausted")
                    : $t("m.AI_Assistant_Get_Hint")
              }}
            </button>
          </div>
          <button
            type="button"
            class="close-btn"
            :aria-label="$t('m.AI_Assistant_Close')"
            @click="visible = false"
          >
            ✕
          </button>
        </div>
      </div>

      <div ref="terminalBody" class="terminal-body">
        <div v-if="!resultOnly && tab === 'ai'" class="ai-chat">
          <!-- 단계 진행 스테퍼 -->
          <div v-if="!isAdminRole" class="hint-stepper">
            <div class="step-track">
              <span
                v-for="n in 5"
                :key="n"
                class="step-dot"
                :class="{ done: n <= problemHintsUsed }"
              ></span>
            </div>
            <span class="step-label">{{ problemHintsUsed }}/5 단계</span>
          </div>

          <!-- 첫 진입 온보딩 -->
          <div v-if="messages.length === 0 && !isLoading" class="ai-empty">
            <div class="ai-empty-avatar">
              <img src="@/assets/images/coplee.svg" alt="AI" />
            </div>
            <p class="ai-empty-title">{{ $t("m.AI_Assistant_Empty_Title") }}</p>
            <p class="ai-empty-sub">
              {{ $t("m.AI_Assistant_Empty_Desc") }}
            </p>
          </div>

          <!-- 메시지 -->
          <div v-for="(msg, i) in renderMessages" :key="i" class="chat-row">
            <div class="avatar" :class="{ thinking: msg.thinking }">
              <img src="@/assets/images/coplee_mini.svg" alt="AI" />
            </div>

            <div v-if="msg.thinking" class="bubble thinking-bubble">
              {{ $t("m.AI_Assistant_Thinking") }}
            </div>

            <div v-else-if="msg.error" class="bubble error">{{ msg.text }}</div>

            <div v-else class="bubble hint-bubble">
              <div v-if="msg.parsed.level" class="hint-level-badge">
                {{ msg.parsed.level }}단계
              </div>

              <template v-if="msg.parsed.sections.length">
                <div
                  v-for="(sec, si) in msg.parsed.sections"
                  :key="si"
                  class="hint-section"
                  :class="sectionClass(sec.label)"
                >
                  <div class="hint-section-label">{{ sec.label }}</div>
                  <div class="hint-section-text">{{ sec.text }}</div>
                </div>
              </template>
              <div v-else class="hint-body">{{ msg.parsed.body }}</div>
            </div>
          </div>
        </div>

        <RunResultPanel v-else :status="runStatus" :result="runResult" />
      </div>
    </div>
  </div>
</template>

<script>
import api from "@oj/api"
import { aiHintErrorText } from "./aiAssistantErrors"
import { mapGetters } from "vuex" // 스토어에서 관리자 여부를 가져오기 위해 추가
import RunResultPanel from "./RunResultPanel.vue"

export default {
  components: {
    RunResultPanel,
  },
  props: {
    resultOnly: {
      type: Boolean,
      default: false,
    },
    result: Object,
    problemID: String,
    contestID: [Number, String],
    code: {
      type: String,
      default: "",
    },
    runStatus: {
      type: String,
      default: "idle",
    },
    runResult: {
      type: Object,
      default: () => ({}),
    },
  },

  data() {
    return {
      visible: false,
      tab: "ai",
      isDragging: false,
      isLoading: false,
      messages: [],
      eventSource: null,

      // DB에서 가져온 사용 횟수를 담을 변수
      problemHintsUsed: 0,
    }
  },

  computed: {
    // Vuex Store에 있는 Admin Role 확인
    ...mapGetters(["isAdminRole"]),

    problemHintsRemaining() {
      return Math.max(0, 5 - this.problemHintsUsed)
    },

    hintsExhausted() {
      if (this.isAdminRole) return false // 관리자는 소진 개념이 없음
      return this.problemHintsRemaining <= 0
    },

    // 각 메시지 텍스트를 단계 배지 + 섹션(진단/힌트/점검) 구조로 파싱
    renderMessages() {
      return this.messages.map((m) => ({
        ...m,
        parsed: m.thinking || m.error ? null : this.parseHint(m.text),
      }))
    },
  },

  methods: {
    // 백엔드 API에서 이전 대화 내역 및 현재 횟수를 불러오는 핵심 함수
    fetchHintHistory() {
      if (!this.problemID || this.contestID) return

      api
        .getAIHintHistory(this.problemID)
        .then((res) => {
          const data = res.data.data
          const logs = (data.logs || []).filter(
            (log) => log.hint_content && log.hint_content.trim() !== "",
          )

          this.problemHintsUsed = logs.length

          // 이전 로그들을 messages 배열에 세팅
          this.messages = logs.map((log) => ({
            text: log.hint_content,
            error: false,
            isHistory: true,
          }))

          this.scrollToBottom()
        })
        .catch((err) => {
          console.error("AI 조교 히스토리를 불러오지 못했습니다.", err)
        })
    },

    show(tab = "ai") {
      this.visible = true
      this.tab = this.resultOnly ? "result" : tab
      // 패널이 열릴 때마다 최신 내역 및 카운트 불러오기
      if (this.tab === "ai") this.fetchHintHistory()
    },

    requestHint() {
      if (this.isLoading || !this.problemID || this.hintsExhausted) return

      this.closeEventSource()
      this.isLoading = true
      this.messages.push({ text: "", thinking: true })
      this.scrollToBottom()
      const thinkingIndex = this.messages.length - 1

      this.eventSource = api.stageAIHint(
        {
          problemID: this.problemID,
          code: this.code,
          contestID: this.contestID,
        },
        {
          chunk: (payload) => {
            if (
              this.messages[thinkingIndex] &&
              this.messages[thinkingIndex].thinking
            ) {
              this.messages.splice(thinkingIndex, 1, {
                text: payload.text || "",
                error: false,
              })
            } else if (this.messages[thinkingIndex]) {
              this.messages[thinkingIndex].text += payload.text || ""
            }
            this.scrollToBottom()
          },

          "app-error": (payload) => {
            this.messages.splice(thinkingIndex, 1, {
              text: aiHintErrorText(this, payload),
              error: true,
            })
            this.scrollToBottom()
            this.isLoading = false
            this.closeEventSource()
          },

          done: () => {
            this.isLoading = false
            this.closeEventSource()
            // 횟수와 내역 갱신
            this.fetchHintHistory()
          },

          failure: () => {
            if (
              this.messages[thinkingIndex] &&
              this.messages[thinkingIndex].thinking
            ) {
              this.messages.splice(thinkingIndex, 1, {
                text: this.$t("m.AI_Assistant_Fetch_Failed"),
                error: true,
              })
              this.scrollToBottom()
            }
            this.isLoading = false
            this.closeEventSource()
          },
        },
      )
    },

    scrollToBottom() {
      this.$nextTick(() => {
        const terminalBody = this.$refs.terminalBody
        if (!terminalBody) return
        terminalBody.scrollTop = terminalBody.scrollHeight
      })
    },

    closeEventSource() {
      if (!this.eventSource) return
      this.eventSource.close()
      this.eventSource = null
    },

    // "[N단계]" + "▸ 라벨\n본문" 형식을 구조로 파싱 (스트리밍 중 부분 텍스트도 안전)
    parseHint(text) {
      const result = { level: null, sections: [], body: "" }
      if (!text) return result
      let rest = text
      const lv = rest.match(/^\s*\[(\d+)단계\]\s*/)
      if (lv) {
        result.level = Number(lv[1])
        rest = rest.slice(lv[0].length)
      }
      if (rest.indexOf("▸") !== -1) {
        rest
          .split("▸")
          .map((s) => s.trim())
          .filter((s) => s)
          .forEach((part) => {
            const nl = part.indexOf("\n")
            if (nl === -1) {
              result.sections.push({ label: part.trim(), text: "" })
            } else {
              result.sections.push({
                label: part.slice(0, nl).trim(),
                text: part.slice(nl + 1).trim(),
              })
            }
          })
      } else {
        result.body = rest.trim()
      }
      return result
    },

    sectionClass(label) {
      if (label.indexOf("진단") !== -1) return "sec-diagnosis"
      if (label.indexOf("점검") !== -1) return "sec-check"
      return "sec-hint"
    },

    startDrag() {
      this.isDragging = true
    },
    onMouseMove(e) {
      if (!this.isDragging) return
      const parentRect = this.$el.parentElement.getBoundingClientRect()
      const editorArea =
        this.$el.parentElement.querySelector(".code-editor-area")
      const editorAreaTop = editorArea
        ? editorArea.getBoundingClientRect().top
        : parentRect.top
      const minPanelHeight = 120
      const minEditorHeight = 220
      const newHeight = parentRect.bottom - e.clientY
      const maxPanelHeight = parentRect.bottom - editorAreaTop - minEditorHeight
      if (maxPanelHeight < minPanelHeight) return

      const nextHeight = Math.min(
        Math.max(newHeight, minPanelHeight),
        maxPanelHeight,
      )
      this.$el.style.height = `${nextHeight}px`
    },
    onMouseUp() {
      this.isDragging = false
    },
  },

  mounted() {
    window.addEventListener("mousemove", this.onMouseMove)
    window.addEventListener("mouseup", this.onMouseUp)
    // 페이지 마운트 시에도 내역 불러오기
    if (this.visible && !this.resultOnly) {
      this.fetchHintHistory()
    }
  },

  beforeDestroy() {
    window.removeEventListener("mousemove", this.onMouseMove)
    window.removeEventListener("mouseup", this.onMouseUp)
    this.closeEventSource()
  },

  watch: {
    // 문제 ID가 바뀔 때 상태 초기화 및 새로운 문제 히스토리 조회
    problemID() {
      if (this.resultOnly) {
        this.visible = false
        return
      }
      this.closeEventSource()
      this.isLoading = false
      this.messages = []
      this.problemHintsUsed = 0
      if (this.visible) {
        this.fetchHintHistory()
      }
    },
  },
}
</script>

<style scoped>
/* 기존 스타일 그대로 유지 (생략 없이 사용하세요) */
.editor-container {
  position: relative;
  height: 260px;
  display: flex;
  flex-direction: column;
  flex: 0 0 auto;
  z-index: 10;
}

.panel-resize-handle {
  height: var(--ps-panel-gap);
  cursor: row-resize;
  background-color: transparent;
  position: relative;
  flex-shrink: 0;
}

.panel-resize-handle::before {
  content: "";
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 24px;
  height: 2px;
  background: rgba(160, 160, 160, 0.6);
  border-radius: 2px;
  transition:
    background-color 0.15s,
    width 0.15s;
}

.panel-resize-handle::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  top: -4px;
  bottom: -4px;
}

.panel-resize-handle:hover::before,
.panel-resize-handle.is-active::before {
  width: calc(100% - 12px);
  background: var(--point-color, #5b64ed);
}

.editor-bottom {
  flex: 1;
  border-top: 1px solid var(--ai-assistant-border-color);
  background: var(--ai-assistant-panel-bg);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.bottom-panel-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 16px;
  border-bottom: 1px solid var(--ai-assistant-header-border-color);
  background: var(--ai-assistant-header-bg);
  flex-shrink: 0;
  height: 42px;
}

.tab-left {
  display: flex;
  gap: 4px;
  height: 100%;
}

.tab-left span {
  cursor: pointer;
  color: var(--ai-assistant-tab-text-color);
  font-size: 14px;
  padding: 0 10px;
  display: flex;
  align-items: center;
  border-bottom: 2px solid transparent;
}

.tab-left span.active {
  color: var(--ai-assistant-tab-active-color);
  border-bottom: 2px solid var(--ai-assistant-tab-active-color);
  font-weight: 600;
}

.tab-right-group {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 10px;
}

.tab-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.hint-count {
  font-size: 12px;
  color: var(--ai-assistant-subtle-text-color);
  white-space: nowrap;
}

.hint-btn {
  background-color: var(--ai-assistant-subtle-bg);
  color: var(--ai-assistant-tab-active-color);
  border: none;
  border-radius: 4px;
  padding: 6px 14px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.hint-btn:hover:not(:disabled) {
  background-color: var(--ai-assistant-subtle-hover-bg);
}

.hint-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.close-btn {
  margin-left: 0;
  color: var(--ai-assistant-close-text-color);
  font-size: 12px;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 4px;
  border: none;
  background: transparent;
}

.close-btn:hover {
  background-color: var(--ai-assistant-close-hover-bg);
  color: var(--ai-assistant-close-hover-text-color);
}

.terminal-body {
  padding: 16px;
  overflow-y: auto;
  flex: 1;
}

.result-only .editor-bottom {
  min-height: 0;
  border: 1px solid var(--border-color);
  border-radius: 7px;
  background-color: var(--ps-content-color);
  color: var(--ps-content-text-color);
}

.run-panel-header {
  flex: 0 0 auto;
  height: var(--ps-header-height);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 6px 0 12px;
  border-bottom: 1px solid var(--border-color);
  background-color: var(--ps-content-color);
  user-select: none;
}

.run-panel-title {
  color: var(--ps-content-title-color);
  font-size: var(--ps-header-title-size);
  font-weight: var(--ps-header-title-weight);
  white-space: nowrap;
}

.run-panel-close {
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--ai-assistant-close-text-color);
  font-size: 13px;
  cursor: pointer;
  transition:
    background-color 0.15s,
    color 0.15s;
}

.run-panel-close:hover {
  background-color: var(--ai-assistant-close-hover-bg);
  color: var(--ai-assistant-close-hover-text-color);
}

.run-panel-close:focus-visible {
  outline: 2px solid var(--submission-primary-btn-bg);
  outline-offset: 2px;
}

.result-only .terminal-body {
  min-height: 0;
}

.ai-chat {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.chat-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.avatar {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px;
}

.avatar img {
  width: 100%;
  height: 100%;
}

.bubble {
  background: var(--ai-assistant-bubble-bg);
  border-radius: 0 12px 12px 12px;
  padding: 12px 16px;
  font-size: 14px;
  color: var(--ai-assistant-bubble-text-color);
  line-height: 1.6;
  max-width: 85%;
  white-space: pre-wrap;
}

.bubble.error {
  color: var(--ai-assistant-error-text-color);
}

.thinking-bubble {
  background: var(--ai-assistant-thinking-bg);
  color: var(--ai-assistant-thinking-text-color);
  font-style: italic;
}

/* 단계 진행 스테퍼 */
.hint-stepper {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 2px;
}

.step-track {
  display: flex;
  gap: 4px;
  flex: 1;
}

.step-dot {
  flex: 1;
  height: 4px;
  border-radius: 2px;
  background: var(--ai-assistant-header-border-color);
}

.step-dot.done {
  background: #5b64ed;
}

.step-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--ai-assistant-subtle-text-color);
  white-space: nowrap;
}

/* 첫 진입 온보딩 */
.ai-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 6px;
  padding: 16px 24px 8px;
}

.ai-empty-avatar {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 11px;
  margin-bottom: 2px;
}

.ai-empty-avatar img {
  width: 100%;
  height: 100%;
}

.ai-empty-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--ai-assistant-bubble-text-color);
}

.ai-empty-sub {
  margin: 0;
  max-width: 340px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--ai-assistant-subtle-text-color);
}

/* 힌트 말풍선: 구조 요소 사이 여백이 pre-wrap으로 빈 줄처럼 보이지 않도록 normal */
.hint-bubble {
  white-space: normal;
}

/* 단계 배지 */
.hint-level-badge {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  color: #fff;
  background: #5b64ed;
  padding: 2px 10px;
  border-radius: 99px;
  margin-bottom: 10px;
}

/* 힌트 섹션 (진단 / 힌트 / 점검 포인트) */
.hint-section {
  margin-bottom: 12px;
}

.hint-section:last-child {
  margin-bottom: 0;
}

.hint-section-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.02em;
  margin-bottom: 4px;
  color: var(--ai-assistant-subtle-text-color);
}

.hint-section-text {
  font-size: 14px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.sec-diagnosis .hint-section-label {
  color: #c2751a;
}

.sec-hint .hint-section-label {
  color: #5b64ed;
}

/* 점검 포인트 = 강조 콜아웃 */
.sec-check {
  background: rgba(91, 100, 237, 0.07);
  border-left: 3px solid #5b64ed;
  padding: 8px 12px;
  border-radius: 0 8px 8px 0;
}

.sec-check .hint-section-label {
  color: #5b64ed;
}

.hint-body {
  font-size: 14px;
  line-height: 1.6;
  white-space: pre-wrap;
}
</style>
