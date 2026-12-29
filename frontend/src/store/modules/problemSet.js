import api from "@oj/api"
import types from "../types"

const state = {
  problemSetID: "",
  problemSet: null,
  problemSetLoading: false,
}

const getters = {
  // 문제집에서 연 문제는 주소에 ?set=<문제집 ID>가 붙는다
  routeProblemSetID(state, getters, rootState) {
    const route = rootState.route
    if (!route || route.name !== "problem-details" || !route.query.set) {
      return ""
    }
    return String(route.query.set)
  },
  problemSetProblems(state) {
    const problems = state.problemSet ? state.problemSet.problems : []
    return problems.map((problem, index) => ({
      ...problem,
      set_order: index + 1,
    }))
  },
  // 문제집에 없는 문제로 들어오면 문제집 화면으로 보지 않는다
  isProblemSetProblem(state, getters, rootState) {
    const setID = getters.routeProblemSetID
    if (!setID || state.problemSetID !== setID) return false
    if (!state.problemSet) return state.problemSetLoading
    return getters.problemSetProblems.some(
      (problem) =>
        String(problem._id) === String(rootState.route.params.problemID),
    )
  },
}

const mutations = {
  [types.START_PROBLEM_SET_LOADING](state, { setID }) {
    if (state.problemSetID !== setID) {
      state.problemSet = null
    }
    state.problemSetID = setID
    state.problemSetLoading = true
  },
  [types.CHANGE_PROBLEM_SET](state, { problemSet }) {
    state.problemSet = problemSet
    state.problemSetLoading = false
  },
  [types.CLEAR_PROBLEM_SET](state) {
    state.problemSetID = ""
    state.problemSet = null
    state.problemSetLoading = false
  },
}

const actions = {
  loadProblemSet({ commit, state }, { setID, force = false }) {
    if (!setID) {
      commit(types.CLEAR_PROBLEM_SET)
      return Promise.resolve()
    }
    if (!force && state.problemSetID === setID && state.problemSet) {
      return Promise.resolve()
    }
    commit(types.START_PROBLEM_SET_LOADING, { setID })
    return api.getProblemSet(setID).then(
      (res) => {
        if (state.problemSetID !== setID) return
        commit(types.CHANGE_PROBLEM_SET, { problemSet: res.data.data })
      },
      (err) => {
        if (state.problemSetID !== setID) return
        commit(types.CHANGE_PROBLEM_SET, { problemSet: state.problemSet })
        throw err
      },
    )
  },
}

export default {
  state,
  getters,
  mutations,
  actions,
}
