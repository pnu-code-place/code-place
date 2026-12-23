import Vue from "vue"
import store from "@/store"
import axios from "axios"
import { configureAxiosRequestId } from "@/utils/request_id"

// axios 전역 설정: baseURL, CSRF 헤더/쿠키, 요청 ID 부여
Vue.prototype.$http = axios
axios.defaults.baseURL = "/api"
axios.defaults.xsrfHeaderName = "X-CSRFToken"
axios.defaults.xsrfCookieName = "csrftoken"
configureAxiosRequestId(axios)

export function translateApiMessage(message) {
  if (typeof message !== "string") {
    return message
  }
  const normalized = message.trim().replace(/\.$/, "")
  const messageMap = {
    "Problem does not exist": "문제를 찾을 수 없습니다.",
    "Problem doesn't exist": "문제를 찾을 수 없습니다.",
    "Problem does not exists": "문제를 찾을 수 없습니다.",
    "Problem not exist": "문제를 찾을 수 없습니다.",
    "Contest does not exist": "대회를 찾을 수 없습니다.",
    "Contest doesn't exist": "대회를 찾을 수 없습니다.",
  }
  return messageMap[normalized] || message
}

export default {
  getPopup() {
    return ajax("popup", "get")
  },
  getStatistics() {
    return ajax("home_statistics", "get")
  },
  getWebsiteConf(params) {
    return ajax("website", "get", {
      params,
    })
  },
  getAnnouncementList(offset, limit, category) {
    let params = {
      offset: offset,
      limit: limit,
    }
    if (category) {
      params.category = category
    }
    return ajax("announcement", "get", {
      params,
    })
  },
  getSWCenterList() {
    return ajax("sw_center_notice", "get")
  },
  login(data) {
    return ajax("login", "post", {
      data,
    })
  },
  checkUsernameOrEmail(username, email) {
    return ajax("check_username_or_email", "post", {
      data: {
        username,
        email,
      },
    })
  },
  applyUserEmailValidCheck(email) {
    return ajax("apply_user_email_valid_check", "post", {
      data: {
        email,
      },
    })
  },
  nicknameValidCheck(nickname) {
    return ajax("nickname_valid_check", "get", {
      params: {
        nickname: nickname,
      },
    })
  },
  userEmailValidCheck(email, code) {
    console.log("applyUserEmailValidCheck email: ", email, code)
    return ajax("user_email_valid_check", "post", {
      data: {
        email,
        code,
      },
    })
  },
  getCollegeList() {
    return ajax("college_list", "get")
  },
  getMajorList(collegeID) {
    return ajax("department_list", "get", {
      params: {
        college_id: collegeID,
      },
    })
  },
  // 注册
  register(data) {
    return ajax("register", "post", {
      data,
    })
  },
  logout() {
    return ajax("logout", "get")
  },
  getCaptcha() {
    return ajax("captcha", "get")
  },
  getUserInfo(username = undefined) {
    return ajax("profile", "get", {
      params: {
        username,
      },
    })
  },
  getDashboardInfo(username) {
    return ajax("profile/dashboard", "get", {
      params: {
        username,
      },
    })
  },
  getUserActivity(username, days = 365) {
    return ajax("profile/activity", "get", {
      params: {
        username,
        days,
      },
    })
  },
  getUserProblemInfo(username, query) {
    return ajax("profile/problem", "get", {
      params: {
        username,
        ...query,
      },
    })
  },
  getPersonalRecommendProblem() {
    return ajax("recommend_problem", "get")
  },

  updateProfile(profile) {
    return ajax("profile", "put", {
      data: profile,
    })
  },
  getHomeRealTimeRanking() {
    return ajax("home_ranking", "get")
  },
  getHomeBonusProblem() {
    return ajax("problem/bonus", "get")
  },
  getWeeklyTopProblems() {
    return ajax("problem/weekly_top", "get")
  },
  getMostDifficultProblem() {
    return ajax("problem/most_difficult_problem", "get")
  },
  freshDisplayID(userID) {
    return ajax("profile/fresh_display_id", "get", {
      params: {
        user_id: userID,
      },
    })
  },
  twoFactorAuth(method, data) {
    return ajax("two_factor_auth", method, {
      data,
    })
  },
  tfaRequiredCheck(email) {
    return ajax("tfa_required", "post", {
      data: {
        email,
      },
    })
  },
  getSessions() {
    return ajax("sessions", "get")
  },
  deleteSession(sessionId) {
    return ajax("sessions", "delete", {
      params: {
        session_id: sessionId,
      },
    })
  },
  applyResetPassword(data) {
    return ajax("apply_reset_password", "post", {
      data,
    })
  },
  resetPassword(data) {
    return ajax("reset_password", "post", {
      data,
    })
  },
  changePassword(data) {
    return ajax("change_password", "post", {
      data,
    })
  },
  changeEmail(data) {
    return ajax("change_email", "post", {
      data,
    })
  },
  getLanguages() {
    return ajax("languages", "get")
  },
  getProblemTagList() {
    return ajax("problem/tags", "get")
  },
  getProblemSetList() {
    return ajax("problem_set", "get")
  },
  getProblemSet(id) {
    return ajax("problem_set", "get", {
      params: { id },
    })
  },
  getProblemList(offset, limit, searchParams) {
    let params = {
      paging: true,
      offset,
      limit,
    }
    Object.keys(searchParams).forEach((element) => {
      if (searchParams[element]) {
        params[element] = searchParams[element]
      }
    })
    return ajax("problem", "get", {
      params: params,
    })
  },
  pickone() {
    return ajax("pickone", "get")
  },
  pickOneSummary() {
    return ajax("pickone", "get", { params: { summary: 1 } })
  },
  getProblem(problemID) {
    return ajax("problem", "get", {
      params: {
        problem_id: problemID,
      },
      silentError: true,
    })
  },
  // 대회 5단계 힌트
  stageAIHint({ problemID, code, contestID }, handlers) {
    let url = `/api/problem/llm_hint?problem_id=${encodeURIComponent(problemID)}`
    if (contestID) url += `&contest_id=${encodeURIComponent(contestID)}`
    if (code) {
      // encodeURIComponent 후 최악 3배 팽창: 4000자 × 3 = ~12KB → nginx 기본 한도(8KB) 이내
      const truncated = code.slice(0, 4000)
      url += `&user_code=${encodeURIComponent(truncated)}`
    }

    const eventSource = new EventSource(url)
    ;["chunk", "app-error", "done"].forEach((name) => {
      eventSource.addEventListener(name, (event) => {
        let payload
        try {
          payload = JSON.parse(event.data)
        } catch (error) {
          if (name === "chunk") return
          payload = {}
        }
        if (handlers[name]) handlers[name](payload)
      })
    })
    eventSource.onerror = () => {
      if (handlers.failure) handlers.failure()
    }

    return { close: () => eventSource.close() }
  },
  // 일반 문제 자유 질문
  chatAIHint({ problemID, contestID, question, code, language }, handlers) {
    const controller = new AbortController()
    let finished = false
    const dispatch = (event, data) => {
      if (event === "done" || event === "app-error") finished = true
      if (handlers[event]) handlers[event](data)
    }

    fetch("/api/problem/llm_hint", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
      },
      body: JSON.stringify({
        problem_id: problemID,
        contest_id: contestID || undefined,
        question,
        code,
        language,
      }),
      signal: controller.signal,
    })
      .then((res) => {
        if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)
        return readSSEStream(res.body, dispatch)
      })
      .then(() => {
        if (!finished && handlers.failure) handlers.failure()
      })
      .catch((err) => {
        if (err.name === "AbortError") return
        if (handlers.failure) handlers.failure(err)
      })

    return { close: () => controller.abort() }
  },
  getAIHintHistory(problemID, contestID) {
    const params = { problem_id: problemID }
    if (contestID) params.contest_id = contestID
    return ajax("problem/ai_hint_history", "get", { params })
  },
  getContestList(offset, limit, searchParams) {
    let params = {
      offset,
      limit,
    }
    if (searchParams !== undefined) {
      Object.keys(searchParams).forEach((element) => {
        if (searchParams[element]) {
          params[element] = searchParams[element]
        }
      })
    }
    return ajax("contests", "get", {
      params,
    })
  },
  getUnderwayContestList(searchParams) {
    let params = {}
    if (searchParams !== undefined) {
      Object.keys(searchParams).forEach((element) => {
        if (searchParams[element]) {
          params[element] = searchParams[element]
        }
      })
    }
    return ajax("contest_underway", "get", { params })
  },
  getNotStartedContestList() {
    return ajax("contest_not_started", "get")
  },
  getContestHistoryList(offset, limit, searchParams) {
    let params = {
      offset,
      limit,
    }
    if (searchParams !== undefined) {
      Object.keys(searchParams).forEach((element) => {
        if (searchParams[element]) {
          params[element] = searchParams[element]
        }
      })
    }
    return ajax("contest_history", "get", {
      params,
    })
  },
  getContest(id) {
    return ajax("contest", "get", {
      params: {
        id,
      },
    })
  },
  getContestAccess(contestID) {
    return ajax("contest/access", "get", {
      params: {
        contest_id: contestID,
      },
    })
  },
  checkContestPassword(contestID, password) {
    return ajax("contest/password", "post", {
      data: {
        contest_id: contestID,
        password,
      },
    })
  },
  getContestAnnouncementList(contestId) {
    return ajax("contest/announcement", "get", {
      params: {
        contest_id: contestId,
      },
    })
  },
  getAnnouncement(announcementId) {
    return ajax("announcement", "get", {
      params: {
        id: announcementId,
      },
    })
  },
  getContestProblemList(contestId, query) {
    const params = { contest_id: contestId }
    if (query) params.query = query
    return ajax("contest/problem", "get", {
      params: params,
    })
  },
  getContestProblem(problemID, contestID) {
    return ajax("contest/problem", "get", {
      params: {
        contest_id: contestID,
        problem_id: problemID,
      },
      silentError: true,
    })
  },
  submitCode(data) {
    return ajax("submission", "post", {
      data,
    })
  },
  runSamples(data) {
    return ajax("sample_run", "post", {
      data,
      silentError: true,
    })
  },
  getSubmissionList(offset, limit, params) {
    params.limit = limit
    params.offset = offset
    return ajax("submissions", "get", {
      params,
    })
  },
  getSubmission(id) {
    return ajax("submission", "get", {
      params: {
        id,
      },
    })
  },
  getSubmissionRank(id) {
    const params = { submission_id: id }
    return ajax("submission_rank", "get", {
      params: params,
    })
  },
  submissionExists(problemID) {
    return ajax("submission_exists", "get", {
      params: {
        problem_id: problemID,
      },
    })
  },
  submissionRejudge(id) {
    return ajax("admin/submission/rejudge", "get", {
      params: {
        id,
      },
    })
  },
  updateSubmission(data) {
    return ajax("submission", "put", {
      data,
    })
  },
  getUserRank(offset, limit, rule = "ACM") {
    let params = {
      offset,
      limit,
      rule,
    }
    return ajax("user_rank", "get", {
      params,
    })
  },
  getSurgeUsers(offset, limit) {
    const params = {
      offset,
      limit,
    }
    return ajax("surge_user_rank", "get", {
      params,
    })
  },
  getMajorRankList(offset, limit) {
    const params = {
      offset,
      limit,
    }
    return ajax("major_rank", "get", { params })
  },
  getContestRank(params) {
    return ajax("contest_rank", "get", {
      params,
    })
  },
  getBanners() {
    return ajax("banner", "get")
  },

  getCommunityPostList(
    offset,
    limit,
    post_type = null,
    question_status = null,
    problem_id = null,
    contest_id = null,
    keyword = null,
    sort_type = null,
    is_mine = null,
  ) {
    const params = {
      offset,
      limit,
    }

    if (post_type) params.post_type = post_type
    if (question_status) params.question_status = question_status
    if (problem_id) params.problem_id = problem_id
    if (contest_id) params.contest_id = contest_id
    if (keyword) params.keyword = keyword
    if (sort_type) params.sort_type = sort_type
    if (is_mine !== null) params.is_mine = is_mine

    return ajax("community/posts", "get", {
      params,
    })
  },

  getCommunityPostDetail(postId) {
    return ajax(`community/posts/${postId}`, "get")
  },

  createCommunityComment(postId, content, parent_comment_id = null) {
    return ajax(`community/posts/${postId}/comments`, "post", {
      data: {
        content,
        parent_comment_id,
      },
    })
  },

  updateCommunityComment(postId, commentId, content) {
    return ajax(`community/posts/${postId}/comments/${commentId}`, "put", {
      data: {
        content,
      },
    })
  },

  deleteCommunityComment(postId, commentId) {
    return ajax(`community/posts/${postId}/comments/${commentId}`, "delete")
  },

  createPost(post) {
    return ajax("community/posts", "post", {
      data: post,
    })
  },

  updateCommunityPost(postId, post) {
    return ajax(`community/posts/${postId}`, "patch", {
      data: post,
    })
  },

  deleteCommunityPost(postId) {
    return ajax(`community/posts/${postId}`, "delete")
  },
}

/**
 * @param url
 * @param method get|post|put|delete...
 * @param options // {params: {}, data: {}} // params for get, data for post
 * @returns {Promise}
 */
function getCookie(name) {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : ""
}

// SSE 응답 파싱
async function readSSEStream(body, dispatch) {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""

  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    // 잘린 멀티바이트 문자 이어 붙이기
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split("\n\n")
    buffer = blocks.pop()

    blocks.forEach((block) => {
      let event = "message"
      let data = ""
      block.split("\n").forEach((line) => {
        if (line.startsWith("event:")) event = line.slice(6).trim()
        else if (line.startsWith("data:")) data += line.slice(5).trim()
      })
      if (!data) return
      let payload
      try {
        payload = JSON.parse(data)
      } catch (error) {
        return
      }
      dispatch(event, payload)
    })
  }
}

function ajax(url, method, options) {
  if (options !== undefined) {
    var { params = {}, data = {}, silentError = false } = options
  } else {
    params = data = {}
    silentError = false
  }
  return new Promise((resolve, reject) => {
    axios({
      url,
      method,
      params,
      data,
    }).then(
      (res) => {
        // API正常返回(status=20x), 是否错误通过有无error判断
        if (res.data.error !== null) {
          if (!silentError) {
            Vue.prototype.$error(translateApiMessage(res.data.data))
          }
          reject(res)
          // 若后端返回为登录，则为session失效，应退出当前登录用户
          if (
            typeof res.data.data === "string" &&
            res.data.data.startsWith("Please login")
          ) {
            store.dispatch("changeModalStatus", {
              mode: "login",
              visible: true,
            })
          }
        } else {
          resolve(res)
          // if (method !== 'get') {
          //   Vue.prototype.$success('Succeeded')
          // }
        }
      },
      (error) => {
        // API请求异常，一般为Server error 或 network error
        const res = error.response || error
        const data = res.data || {}
        const message = data.data || error.message || "Server error"
        if (!silentError) {
          Vue.prototype.$error(translateApiMessage(message))
        }
        reject(error)
        if (typeof message === "string" && message.startsWith("Please login")) {
          store.dispatch("changeModalStatus", {
            mode: "login",
            visible: true,
          })
        }
      },
    )
  })
}
