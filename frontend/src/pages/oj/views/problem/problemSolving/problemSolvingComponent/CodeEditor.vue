<template>
  <div
    class="code-editor-wrapper"
    :style="{ '--code-editor-font-size': fontSize + 'px' }"
  >
    <codemirror
      ref="myCm"
      :value="value"
      :key="key"
      :options="cmOptions"
      @ready="onCmReady"
      @input="onCmCodeChange"
      @changes="onCmChanges"
    >
    </codemirror>
  </div>
</template>

<script>
// language js
import "codemirror/mode/javascript/javascript.js"
import { codemirror } from "vue-codemirror"

// require styles
import "codemirror/lib/codemirror.css"
import "codemirror/theme/ayu-mirage.css" //dark mode 고정
import "../../../../../../styles/github-light.css" //bright mode 고정

// mode
import "codemirror/mode/clike/clike.js"
import "codemirror/mode/python/python.js"
import "codemirror/mode/go/go.js"
import "codemirror/mode/javascript/javascript.js"

// active-line.js
import "codemirror/addon/selection/active-line.js"
import utils from "../../../../../../utils/utils"

// match-bracket
import "codemirror/addon/edit/matchbrackets.js"

// foldGutter
import "codemirror/addon/fold/foldgutter.css"
import "codemirror/addon/fold/foldgutter.js"
import "codemirror/addon/fold/brace-fold.js"
import "codemirror/addon/fold/indent-fold.js"
import "codemirror/addon/edit/closebrackets.js"
// VS Code와 비슷한 단축키. VS Code 기본 단축키 상당수가 Sublime에서 왔다
import "codemirror/addon/comment/comment.js"
import "codemirror/keymap/sublime.js"
import { mapGetters } from "vuex"

// VS Code의 Shift+Alt+↑: 줄을 복사하고 커서는 위쪽 줄에 둔다
function copyLineUp(cm) {
  const cursorOnly = !cm.somethingSelected()
  cm.execCommand("duplicateLine")
  if (cursorOnly) {
    cm.setSelections(
      cm.listSelections().map((r) => ({
        anchor: { line: r.anchor.line - 1, ch: r.anchor.ch },
        head: { line: r.head.line - 1, ch: r.head.ch },
      })),
    )
  }
}

export default {
  name: "CodeEditor",
  components: {
    codemirror,
  },
  props: {
    value: {
      type: String,
      default: "",
    },
    languages: {
      type: Array,
      default: () => {
        return ["C", "C++", "Java", "Python3"]
      },
    },
    language: {
      type: String,
      default: "C++",
    },
    cursorPos: {
      type: Object,
    },
    allowPaste: {
      type: Boolean,
      default: true,
    },
    fontSize: {
      type: Number,
      default: 14,
    },
  },
  data() {
    return {
      key: 0,
      code: "",
      cmOptions: {
        tabSize: 4,
        mode: "text/x-csrc",
        theme: this.isDarkMode ? "ayu-mirage" : "github-light",
        lineNumbers: true,
        line: true,
        styleActiveLine: true,
        lineWrapping: true,
        // 인덴트 사이즈
        indentUnit: 4,
        // 여러 라인을 동시에 탭할때 인덴트 함
        keyMap: "sublime",
        // Sublime과 VS Code가 다른 키만 VS Code 쪽으로 맞춘다
        extraKeys: {
          Tab: "indentMore",
          "Shift-Tab": "indentLess",
          "Alt-Up": "swapLineUp",
          "Alt-Down": "swapLineDown",
          "Shift-Alt-Up": copyLineUp,
          "Shift-Alt-Down": "duplicateLine",
          "Shift-Cmd-K": "deleteLine",
          "Cmd-Alt-Up": "addCursorToPrevLine",
          "Cmd-Alt-Down": "addCursorToNextLine",
        },
        foldGutter: true,
        smartIndent: true,
        autofocus: true,
        autoCloseBrackets: true,
        autoResize: true,
        gutters: ["CodeMirror-linenumbers", "CodeMirror-foldgutter"],
        scrollbarStyle: "native",
        matchBrackets: true,
      },
      mode: {
        "C++": "text/x-csrc",
      },
    }
  },
  methods: {
    onCmReady(cm) {
      if (cm) {
        cm.setOption("lineWrapping", true)
      }
    },
    // 사용자가 직접한 입력을 이벤트로 보낸다.
    // 저장된 코드,기본 코드 자동 채움 제외함~
    onCmChanges(cm, changes) {
      if (changes.some((c) => c.origin && c.origin !== "setValue")) {
        this.$emit("user-input")
      }
    },
    onCmCodeChange(newCode) {
      this.$emit("update:value", newCode)
      this.emitCursorPos()
    },
    emitCursorPos() {
      this.$emit("update:cursorPos", {
        ln: this.codemirror.doc.getCursor().line,
        ch: this.codemirror.doc.getCursor().ch,
      })
    },
    blockPasteFromExternalSource() {
      let lastInternalText = ""

      // 내부 복사 이벤트 감지
      this.codemirror.on("copy", (cm) => {
        lastInternalText = cm.getSelection()
      })

      // 잘라내기 이벤트 감지
      this.codemirror.on("cut", (cm) => {
        lastInternalText = cm.getSelection()
      })

      // 붙여넣기 이벤트 처리
      this.codemirror.on("paste", (cm, e) => {
        // 기본 붙여넣기 동작 방지
        e.preventDefault()

        if (this.allowPaste === true) {
          // 붙여넣기 허용 시 기본 동작 수행
          cm.replaceSelection(e.clipboardData.getData("text"))
          return
        }

        // 붙여넣기 금지 시 클립보드 내용 확인
        // 클립보드의 내용 가져오기
        navigator.clipboard.readText().then((clipText) => {
          // 클립보드 내용이 마지막으로 내부에서 복사 또는 잘라내기한 텍스트와 일치하는지 확인
          if (clipText === lastInternalText) {
            // 내부에서 복사 또는 잘라내기한 텍스트라면 붙여넣기 허용
            cm.replaceSelection(clipText)
          } else {
            // 외부 텍스트라면 경고 메시지 표시
            alert(this.$t("m.Code_Editor_External_Paste_Blocked"))
          }
        })
      })
    },
    resetCM() {
      this.$emit("update:value", "")
    },
    onLangChange(newVal) {
      this.codemirror.setOption("mode", this.mode[newVal])
      this.$emit("changeLang", newVal)
    },
  },
  computed: {
    ...mapGetters(["isDarkMode"]),
    codemirror() {
      return this.$refs.myCm.codemirror
    },
  },
  mounted() {
    let customTheme = this.isDarkMode ? "ayu-mirage" : "github-light"
    this.codemirror.setOption("theme", customTheme)
    this.codemirror.setOption("lineWrapping", true)

    this.code = this.value
    this.codemirror.on("cursorActivity", this.emitCursorPos)

    utils.getLanguages().then((languages) => {
      let mode = {}
      languages.forEach((lang) => {
        mode[lang.name] = lang.content_type
      })
      this.mode = mode
      this.codemirror.setOption("mode", this.mode[this.language])
    })

    let checkContest = this.$route.path.split("/").indexOf("contest") > 0
    if (checkContest) {
      this.blockPasteFromExternalSource()
    }
    this.emitCursorPos()
  },
  beforeDestroy() {
    if (this.codemirror) {
      this.codemirror.off("cursorActivity", this.emitCursorPos)
    }
  },
  watch: {
    isDarkMode(value) {
      let customTheme = value ? "ayu-mirage" : "github-light"
      this.codemirror.setOption("theme", customTheme)
    },
    language(value) {
      this.codemirror.setOption("mode", this.mode[value])
    },
    fontSize() {
      this.$nextTick(() => {
        if (this.$refs.myCm && this.$refs.myCm.codemirror) {
          this.$refs.myCm.codemirror.refresh()
        }
      })
    },
  },
}
</script>

<style>
.code-editor-wrapper .CodeMirror {
  height: 100% !important;
  font-size: var(--code-editor-font-size, 14px);
  border-radius: 7px;
  border: 1px solid var(--border-color);
}

.code-editor-wrapper .CodeMirror-scroll {
  overflow-x: hidden !important;
}

.code-editor-wrapper .CodeMirror-lines {
  padding-right: 12px !important;
}

.code-editor-wrapper .CodeMirror pre.CodeMirror-line,
.code-editor-wrapper .CodeMirror pre.CodeMirror-line-like,
.code-editor-wrapper .CodeMirror-wrap pre.CodeMirror-line,
.code-editor-wrapper .CodeMirror-wrap pre.CodeMirror-line-like {
  padding-right: 32px !important;
  word-break: break-all !important;
  word-wrap: break-word !important;
  overflow-wrap: anywhere !important;
  white-space: pre-wrap !important;
}

.code-editor-wrapper {
  flex: 1 1 auto;
  min-height: 0;
}

.code-editor-wrapper .vue-codemirror {
  height: 100%;
}

.cm-s-ayu-mirage .CodeMirror-matchingbracket {
  text-decoration: none !important;
  color: white !important;
  background: #283a61;
}
</style>
