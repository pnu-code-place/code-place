import {
  GA4_MEASUREMENT_IDS,
  GA4_DEBUG_HOSTNAMES,
  GA4_EXCLUDED_PATH_PREFIXES,
} from "@/utils/constants"

function hasExcludedPath(url) {
  return GA4_EXCLUDED_PATH_PREFIXES.some((prefix) => url.includes(prefix))
}

let measurementId = null

function gtag() {
  window.dataLayer.push(arguments)
}

// GA4 실행
export function initAnalytics() {
  if (measurementId) {
    return
  }

  const id = GA4_MEASUREMENT_IDS[window.location.hostname]
  if (!id || hasExcludedPath(window.location.pathname)) {
    return
  }
  measurementId = id

  window.dataLayer = window.dataLayer || []
  window.gtag = gtag
  gtag("js", new Date())
  // dev는 DebugView 확인
  const isDebug = GA4_DEBUG_HOSTNAMES.includes(window.location.hostname)
  const config = isDebug ? { debug_mode: true } : {}
  // 직전 페이지 주소에 토큰이 있으면 referrer에서 제거
  if (hasExcludedPath(document.referrer)) {
    config.page_referrer = window.location.origin
  }
  gtag("config", measurementId, config)

  const script = document.createElement("script")
  script.async = true
  script.src = `https://www.googletagmanager.com/gtag/js?id=${measurementId}`
  document.head.appendChild(script)
}

// DB의 user_id 전송
export function setAnalyticsUserId(userId) {
  if (!measurementId) {
    return
  }
  gtag("set", { user_id: userId ? String(userId) : null })
}

// GA4 이벤트 전송
export function trackEvent(name, params = {}) {
  if (!measurementId) {
    return
  }
  gtag("event", name, params)
}
