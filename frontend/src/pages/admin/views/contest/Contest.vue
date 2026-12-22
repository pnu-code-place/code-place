<template>
  <div class="view">
    <Panel :title="$t('m.CreateContent')">
      <div class="detailCard">
        <!-- 제목 -->
        <div class="form-group">
          <label class="custom-label">
            <span class="required-asterisk">*</span>{{ $t("m.ContestTitle") }}
          </label>
          <el-input
            v-model="contest.title"
            :placeholder="$t('m.ContestTitle')"
          />
        </div>

        <!-- 설명 -->
        <div class="form-group">
          <label class="custom-label">
            <span class="required-asterisk">*</span
            >{{ $t("m.ContestDescription") }}
          </label>
          <Simditor ref="descEditor" v-model="contest.description" />
        </div>

        <!-- 시작/종료 시간 -->
        <div class="form-row">
          <div class="form-group form-col">
            <label class="custom-label">
              <span class="required-asterisk">*</span
              >{{ $t("m.Contest_Start_Time") }}
            </label>
            <el-date-picker
              v-model="contest.start_time"
              type="datetime"
              style="width: 100%"
              :placeholder="$t('m.Contest_Start_Time')"
            />
          </div>
          <div class="form-group form-col">
            <label class="custom-label">
              <span class="required-asterisk">*</span
              >{{ $t("m.Contest_End_Time") }}
            </label>
            <el-date-picker
              v-model="contest.end_time"
              type="datetime"
              style="width: 100%"
              :placeholder="$t('m.Contest_End_Time')"
            />
          </div>
        </div>

        <!-- 규칙 유형 -->
        <div class="form-group">
          <label class="custom-label">{{ $t("m.Contest_Rule_Type") }}</label>
          <div class="segmented-control">
            <label class="custom-radio">
              <input
                type="radio"
                v-model="contest.rule_type"
                value="ACM"
                :disabled="disableRuleType"
              />
              <span class="radio-text">ACM</span>
            </label>
            <label class="custom-radio">
              <input
                type="radio"
                v-model="contest.rule_type"
                value="OI"
                :disabled="disableRuleType"
              />
              <span class="radio-text">OI</span>
            </label>
          </div>
        </div>

        <!-- 스위치 항목들 -->
        <div class="form-group">
          <label class="custom-label">{{ $t("m.Setting") }}</label>
          <div class="toggle-row">
            <div class="toggle-item">
              <span id="contest-status-label" class="toggle-label">
                {{ $t("m.Contest_Status") }}
                <el-tooltip
                  content="활성화하면 참가자에게 대회가 노출됩니다."
                  placement="top"
                >
                  <i class="el-icon-question help-icon"></i>
                </el-tooltip>
              </span>
              <label class="spj-toggle">
                <input
                  type="checkbox"
                  v-model="contest.visible"
                  aria-labelledby="contest-status-label"
                />
                <span
                  class="spj-toggle-track"
                  :class="{ 'is-on': contest.visible }"
                ></span>
              </label>
            </div>

            <div class="toggle-item">
              <span id="real_time_rank_label" class="toggle-label">
                {{ $t("m.Real_Time_Rank") }}
                <el-tooltip
                  content="대회 진행 중 실시간으로 순위를 공개합니다."
                  placement="top"
                >
                  <i class="el-icon-question help-icon"></i>
                </el-tooltip>
              </span>
              <label class="spj-toggle">
                <input
                  type="checkbox"
                  v-model="contest.real_time_rank"
                  aria-labelledby="real_time_rand_label"
                />
                <span
                  class="spj-toggle-track"
                  :class="{ 'is-on': contest.real_time_rank }"
                ></span>
              </label>
            </div>

            <div class="toggle-item">
              <span id="allow_paste_label" class="toggle-label">
                {{ $t("m.Allow_Paste") }}
                <el-tooltip
                  content="에디터에 붙여넣기를 허용합니다."
                  placement="top"
                >
                  <i class="el-icon-question help-icon"></i>
                </el-tooltip>
              </span>
              <label class="spj-toggle">
                <input
                  type="checkbox"
                  v-model="contest.allow_paste"
                  aria-labelledby="allow_paste_label"
                />
                <span
                  class="spj-toggle-track"
                  :class="{ 'is-on': contest.allow_paste }"
                ></span>
              </label>
            </div>

            <div v-if="aiAssistantSelectable" class="toggle-item">
              <span id="allow_ai_label" class="toggle-label">
                {{ $t("m.AIAssistant_allow") }}
                <el-tooltip
                  content="대회 진행 중 AI 조교 사용을 허용합니다."
                  placement="top"
                >
                  <i class="el-icon-question help-icon"></i>
                </el-tooltip>
              </span>

              <label class="spj-toggle">
                <input
                  type="checkbox"
                  v-model="contest.ai_assistant_enabled"
                  aria-labelledby="allow_ai_label"
                />
                <span
                  class="spj-toggle-track"
                  :class="{ 'is-on': contest.ai_assistant_enabled }"
                ></span>
              </label>
            </div>

            <div class="toggle-item">
              <span id="allow_sample_run_label" class="toggle-label">
                {{ $t("m.Sample_Run_allow") }}
                <el-tooltip
                  content="대회 진행 중 예제 실행 기능을 허용합니다."
                  placement="top"
                >
                  <i class="el-icon-question help-icon"></i>
                </el-tooltip>
              </span>

              <label class="spj-toggle">
                <input
                  type="checkbox"
                  v-model="contest.sample_run_enabled"
                  aria-labelledby="allow_sample_run_label"
                />
                <span
                  class="spj-toggle-track"
                  :class="{ 'is-on': contest.sample_run_enabled }"
                ></span>
              </label>
            </div>
          </div>

          <!-- AI 조교 세부 설정, 대화형은 문제당 질문 횟수 입력 -->
          <div
            v-if="aiAssistantSelectable && contest.ai_assistant_enabled"
            class="ai-panel"
          >
            <div class="ai-panel-row">
              <span class="ai-panel-label">{{ $t("m.AIAssistant_Mode") }}</span>
              <div class="segmented-control ai-segmented">
                <label class="custom-radio">
                  <input
                    type="radio"
                    v-model="contest.ai_assistant_mode"
                    value="stage"
                  />
                  <span class="radio-text">{{
                    $t("m.AIAssistant_Mode_Stage")
                  }}</span>
                </label>
                <label class="custom-radio">
                  <input
                    type="radio"
                    v-model="contest.ai_assistant_mode"
                    value="chat"
                  />
                  <span class="radio-text">{{
                    $t("m.AIAssistant_Mode_Chat")
                  }}</span>
                </label>
              </div>
              <span class="ai-panel-hint">{{
                contest.ai_assistant_mode === "chat"
                  ? $t("m.AIAssistant_Mode_Chat_Desc")
                  : $t("m.AIAssistant_Mode_Stage_Desc")
              }}</span>
            </div>
            <div class="ai-panel-row">
              <span class="ai-panel-label">{{
                $t("m.AIAssistant_Chat_Limit")
              }}</span>
              <template v-if="contest.ai_assistant_mode === 'chat'">
                <el-input-number
                  v-model="contest.ai_assistant_chat_limit"
                  :min="1"
                  :max="100"
                  :step="1"
                  step-strictly
                  size="small"
                  style="width: 120px"
                />
                <span class="ai-panel-unit">{{
                  $t("m.AIAssistant_Limit_Unit")
                }}</span>
              </template>
              <span v-else class="ai-panel-fixed">{{
                $t("m.AIAssistant_Stage_Fixed")
              }}</span>
            </div>
          </div>
        </div>

        <!-- 비밀번호 -->
        <div class="form-group form-half">
          <label class="custom-label">{{ $t("m.Contest_Password") }}</label>
          <el-input
            v-model="contest.password"
            :placeholder="$t('m.Contest_Password')"
          />
        </div>

        <!-- IP 범위 -->
        <div class="form-group">
          <label class="custom-label">
            {{ $t("m.Allowed_IP_Ranges") }}
            <button class="add-btn" @click="addIPRange">
              <i class="el-icon-plus"></i> 추가
            </button>
          </label>
          <div
            v-for="(range, index) in contest.allowed_ip_ranges"
            :key="index"
            class="ip-range-row"
          >
            <el-input
              v-model="range.value"
              :placeholder="$t('m.CIDR_Network')"
              class="ip-input"
            />
            <button
              class="remove-btn"
              :disabled="contest.allowed_ip_ranges.length === 1"
              @click="removeIPRange(range)"
            >
              <i class="el-icon-delete"></i>
            </button>
          </div>
        </div>
      </div>
      <div class="save-wrapper">
        <save @click.native="saveContest"></save>
      </div>
    </Panel>
  </div>
</template>

<script>
import api from "../../api.js"
import Simditor from "../../components/Simditor.vue"

export default {
  name: "CreateContest",
  components: {
    Simditor,
  },
  data() {
    return {
      title: "Create Contest",
      disableRuleType: false,
      contest: {
        title: "",
        description: "",
        start_time: "",
        end_time: "",
        rule_type: "ACM",
        password: "",
        real_time_rank: true,
        visible: true,
        allow_paste: true,
        ai_assistant_enabled: false,
        ai_assistant_mode: "stage",
        ai_assistant_chat_limit: 3,
        sample_run_enabled: false,
        allowed_ip_ranges: [{ value: "" }],
      },
    }
  },
  computed: {
    // OI 대회는 AI 조교를 쓸 수 없음
    aiAssistantSelectable() {
      return this.contest.rule_type === "ACM"
    },
  },
  watch: {
    "contest.rule_type"(ruleType) {
      if (ruleType !== "ACM") this.contest.ai_assistant_enabled = false
    },
  },
  methods: {
    async saveContest() {
      let funcName =
        this.$route.name === "edit-contest" ? "editContest" : "createContest"
      if (!this.contest.title) {
        this.$error("Title is required")
        return
      }
      if (!this.contest.description) {
        this.$error("Description is required")
        return
      }
      if (!this.contest.start_time || !this.contest.end_time) {
        this.$error("Start time and end time are required")
        return
      }
      if (
        new Date(this.contest.start_time) >= new Date(this.contest.end_time)
      ) {
        this.$error("Start time must occur earlier than end time")
        return
      }
      try {
        this.contest.description =
          await this.$refs.descEditor.uploadPendingImages()
      } catch (e) {
        this.$error("Image upload failed: " + e.message)
        return
      }
      if (
        this.contest.ai_assistant_enabled &&
        this.contest.ai_assistant_mode === "chat" &&
        !this.contest.ai_assistant_chat_limit
      ) {
        this.$error(this.$t("m.AIAssistant_Chat_Limit_Required"))
        return
      }
      let data = Object.assign({}, this.contest)
      let ranges = []
      for (let v of data.allowed_ip_ranges) {
        if (v.value !== "") {
          ranges.push(v.value)
        }
      }
      data.allowed_ip_ranges = ranges
      api[funcName](data)
        .then(() => {
          this.$router.push({
            name: "contest-list",
            query: { refresh: "true" },
          })
        })
        .catch(() => {})
    },
    addIPRange() {
      this.contest.allowed_ip_ranges.push({ value: "" })
    },
    removeIPRange(range) {
      let index = this.contest.allowed_ip_ranges.indexOf(range)
      if (index !== -1) {
        this.contest.allowed_ip_ranges.splice(index, 1)
      }
    },
  },
  mounted() {
    if (this.$route.name === "edit-contest") {
      this.title = "Edit Contest"
      this.disableRuleType = true
      api
        .getContest(this.$route.params.contestId)
        .then((res) => {
          let data = res.data.data
          let ranges = data.allowed_ip_ranges.map((v) => ({ value: v }))
          if (ranges.length === 0) ranges.push({ value: "" })
          if (data.allow_paste === undefined) data.allow_paste = true
          this.contest = data
          this.contest.allowed_ip_ranges = ranges
        })
        .catch(() => {})
    }
  },
}
</script>

<style scoped lang="less">
.detailCard {
  padding: 10px 0 20px;
}

.save-wrapper {
  display: flex;
  justify-content: flex-end;
  padding: 16px 20px;
}

.custom-label {
  font-size: 14px;
  color: #606266;
  line-height: 40px;
  padding: 0 0 10px;
  display: inline-block;
  font-weight: 700;
}

.required-asterisk {
  color: #f56c6c;
  margin-right: 4px;
}

.form-group {
  display: flex;
  flex-direction: column;
  margin-bottom: 22px;
}

.form-row {
  display: flex;
  gap: 20px;
  margin-bottom: 22px;
}

.form-col {
  flex: 1;
  margin-bottom: 0;
}

.form-half {
  max-width: 360px;
}

/* 라디오 버튼 */
.segmented-control {
  display: inline-flex;
  align-self: flex-start;
  background-color: #f1f5f9;
  padding: 4px;
  border-radius: 8px;
  gap: 2px;
  margin-top: 10px;
}

.custom-radio {
  cursor: pointer;
  display: inline-flex;
  margin: 0;

  input[type="radio"] {
    display: none;
  }

  .radio-text {
    display: inline-block;
    padding: 6px 18px;
    border-radius: 6px;
    font-size: 14px;
    font-weight: 500;
    color: #64748b;
    transition: all 0.25s cubic-bezier(0.2, 0.8, 0.2, 1);
    user-select: none;
  }

  input[type="radio"]:checked + .radio-text {
    background-color: #ffffff;
    color: #0f172a;
    box-shadow:
      0 1px 3px rgba(0, 0, 0, 0.1),
      0 1px 2px rgba(0, 0, 0, 0.06);
  }

  input[type="radio"]:disabled + .radio-text {
    opacity: 0.5;
    cursor: not-allowed;
  }

  &:hover input[type="radio"]:not(:checked):not(:disabled) + .radio-text {
    color: #334155;
  }
}

/* 토글 */
.toggle-row {
  display: flex;
  gap: 32px;
  align-items: center;
  flex-wrap: wrap;
}

.ai-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-self: flex-start;
  min-width: 480px;
  max-width: 100%;
  margin-top: 16px;
  padding: 16px 20px;
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}

.ai-panel-row {
  display: flex;
  align-items: center;
  min-height: 36px;
}

.ai-panel-label {
  flex: 0 0 160px;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 600;
  color: #64748b;
}

.ai-segmented {
  flex-shrink: 0;
  margin-top: 0;
  background-color: #e8edf3;
}

.ai-panel-unit {
  margin-left: 8px;
  font-size: 13px;
  color: #64748b;
}

.ai-panel-hint {
  margin-left: 12px;
  white-space: nowrap;
  font-size: 13px;
  color: #94a3b8;
}

.ai-panel-fixed {
  font-size: 14px;
  color: #334155;
}

.toggle-item {
  display: flex;
  align-items: center;
  gap: 10px;
}

.toggle-label {
  font-size: 14px;
  color: #606266;
  user-select: none;
}

.spj-toggle {
  display: inline-flex;
  align-items: center;
  cursor: pointer;
  user-select: none;

  input[type="checkbox"] {
    display: none;
  }

  .spj-toggle-track {
    position: relative;
    width: 44px;
    height: 24px;
    background-color: #dcdfe6;
    border-radius: 12px;
    transition: background-color 0.25s ease;
    flex-shrink: 0;

    &::after {
      content: "";
      position: absolute;
      top: 3px;
      left: 3px;
      width: 18px;
      height: 18px;
      background-color: #ffffff;
      border-radius: 50%;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
      transition: transform 0.25s ease;
    }
  }

  .spj-toggle-track.is-on {
    background-color: #409eff;

    &::after {
      transform: translateX(20px);
    }
  }
}

.help-icon {
  margin-left: 4px;
  font-size: 13px;
  color: #909399;
  cursor: pointer;
}

/* IP 범위 */
.ip-range-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.ip-input {
  max-width: 360px;
}

.add-btn {
  margin-left: 12px;
  padding: 2px 10px;
  font-size: 12px;
  font-weight: 600;
  border: 1px dashed #dcdfe6;
  border-radius: 4px;
  background: none;
  color: #909399;
  cursor: pointer;
  transition: all 0.2s;
  vertical-align: middle;

  &:hover {
    border-color: #409eff;
    color: #409eff;
  }
}

.remove-btn {
  padding: 6px 10px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  background: none;
  color: #f56c6c;
  cursor: pointer;
  font-size: 14px;
  transition: all 0.2s;

  &:hover {
    background-color: #fef0f0;
    border-color: #f56c6c;
  }

  &:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
}

/deep/ .simditor {
  border-radius: 8px;
  border: 1px solid #dcdfe6;

  .simditor-wrapper {
    border-radius: 8px;
  }

  .simditor-toolbar {
    border-radius: 8px 8px 0 0;
    border-bottom: 1px solid #dcdfe6;
    background: #f5f7fa;
  }

  .simditor-body {
    min-height: 200px;
    padding: 15px;
    border-radius: 0 0 8px 8px;
  }
}
</style>
