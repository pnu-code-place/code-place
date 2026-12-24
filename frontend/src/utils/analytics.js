import {
  GA4_MEASUREMENT_IDS,
  GA4_DEBUG_HOSTNAMES,
  GA4_EXCLUDED_PATH_PREFIXES,
  STORAGE_KEY,
} from "@/utils/constants"
import storage from "@/utils/storage"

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
  // 지난 방문에서 측정 제외 대상으로 확인된 브라우저는 첫 페이지 조회부터 보내지 않는다
  if (storage.get(STORAGE_KEY.GA4_EXCLUDED)) {
    window[`ga-disable-${measurementId}`] = true
  }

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

// 측정 제외 여부 설정 (최고 관리자는 GA4로 아무것도 보내지 않는다)
// 로그인 정보는 페이지를 연 뒤에 도착하므로, 다음 방문을 위해 브라우저에도 저장해 둔다
export function setAnalyticsExcluded(excluded) {
  if (excluded) {
    storage.set(STORAGE_KEY.GA4_EXCLUDED, true)
  } else {
    storage.remove(STORAGE_KEY.GA4_EXCLUDED)
  }
  if (measurementId) {
    window[`ga-disable-${measurementId}`] = !!excluded
  }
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
