<template>
  <div class="code-highlight-wrapper" :class="themeClass">
    <code ref="code" :class="languageClass" v-html="highlightedCode"></code>
  </div>
</template>

<script>
import hljs from "highlight.js"
import "highlight.js/styles/solarized-light.css"
import "highlight.js/styles/atom-one-dark.css"

/**
 * 코드 하이라이팅 컴포넌트
 * highlight.js를 사용하여 코드 구문 강조 표시를 제공하며,
 * 라이트/다크 테마 지원 및 에러 메시지 표시 기능을 포함합니다.
 */
export default {
  name: "CodeHighlight",

  props: {
    /**
     * 컴포넌트 타입
     * @type {String}
     * @default "code"
     * @description "code" - 일반 코드 하이라이팅, "error" - 에러 메시지 표시 (하이라이팅 없음), "plaintext" - 일반 텍스트 표시
     */
    type: { type: String, default: "code" },

    /**
     * 표시할 코드 내용
     * @type {String}
     * @required
     * @description 하이라이팅할 코드 문자열
     */
    code: { type: String, required: true },

    /**
     * 프로그래밍 언어 타입
     * @type {String}
     * @default "plaintext"
     * @description highlight.js에서 지원하는 언어 코드 (예: javascript, python, css 등)
     */
    language: { type: String, default: "plaintext" },

    /**
     * 테마 설정
     * @type {Boolean}
     * @default false
     * @description false - 라이트 테마, true - 다크 테마
     */
    isDarkMode: { type: Boolean, default: false },
  },

  computed: {
    /**
     * 하이라이팅된 코드 HTML 반환
     * @returns {String} 하이라이팅된 HTML 코드 또는 원본 코드
     */
    highlightedCode() {
      // 코드가 없으면 빈 문자열 반환
      if (!this.code) return ""

      // 에러 타입은 하이라이팅 없이 글자 그대로 보여 준다 (v-html이므로 HTML 이스케이프)
      if (this.type !== "code") {
        return this.code.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      }

      try {
        return hljs.highlight(this.language, this.code).value
      } catch (e) {
        // 언어 지정 실패 시 자동 감지로 하이라이팅
        return hljs.highlightAuto(this.code).value
      }
    },

    /**
     * 코드 태그에 적용할 CSS 클래스 반환
     * @returns {String} hljs 및 언어별 클래스명
     */
    languageClass() {
      return "hljs " + (this.language ? "language-" + this.language : "")
    },

    /**
     * 테마 및 타입에 따른 CSS 클래스 반환
     * @returns {String} 테마 클래스 및 에러 클래스 조합
     */
    themeClass() {
      // 기본 테마 클래스 설정 (다크/라이트)
      let themeClass = this.isDarkMode ? "dark-theme" : "light-theme"

      // 에러 타입인 경우 에러 스타일 클래스 추가
      if (this.type === "error") {
        themeClass += " error-info"
      }

      return themeClass
    },
  },
}
</script>

<style scoped>
.dark-theme {
  --dropdown-bg: #1e1e1e;
  --dropdown-text: #d4d4d4;
  --border-color: #333333;
  --error-bg: #2d1b1b;
  --error-text: #f87171;
  --error-border: #7f1d1d;
  --box-shadow: 0 2px 8px rgba(255, 255, 255, 0.06);
  --box-shadow-hover: 0 4px 12px rgba(255, 255, 255, 0.1);
}

.light-theme {
  --dropdown-bg: #ffffff;
  --dropdown-text: #1f2937;
  --border-color: #e5e7eb;
  --error-bg: #fef2f2;
  --error-text: #dc2626;
  --error-border: #fecaca;
  --box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  --box-shadow-hover: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.error-info {
  background-color: var(--error-bg) !important;
  color: var(--error-text) !important;
  border: 1px solid var(--error-border) !important;
  /* 에러 메세지 줄바꿈 개선 */
  white-space: pre-wrap !important;
  word-break: break-word;
  overflow-wrap: anywhere;
}

.code-highlight-wrapper {
  margin: 0;
  padding: 16px;
  border-radius: 8px;
  font-size: 14px;
  font-family:
    "JetBrains Mono", "Noto Sans KR", "Apple SD Gothic Neo", "Menlo", "Monaco",
    "Consolas", monospace;
  font-variant-ligatures: none;
  white-space: pre;
  background-color: var(--dropdown-bg);
  color: var(--dropdown-text);
  border: 1px solid var(--border-color);
  box-shadow: var(--box-shadow);
  transition: all 0.2s ease;

  &::-webkit-scrollbar {
    width: 8px;
    height: 8px;
  }
  &::-webkit-scrollbar-track {
    background: var(--dropdown-bg);
    border-radius: 4px;
  }
  &::-webkit-scrollbar-thumb {
    background-color: var(--border-color);
    border-radius: 4px;
    border: 2px solid var(--dropdown-bg);
  }
}

.code-highlight-wrapper:hover {
  box-shadow: var(--box-shadow-hover);
}

code {
  background: unset;
  color: inherit;
  font-family: inherit;
  font-size: inherit;
}
</style>
