<template>
  <div class="view">
    <Panel :title="form.id ? '문제집 수정' : $t('m.Create_ProblemSet')">
      <el-form label-position="top" @submit.native.prevent>
        <el-form-item label="제목" required>
          <el-input v-model="form.title" maxlength="128"></el-input>
        </el-form-item>
        <el-form-item label="설명">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            maxlength="1000"
          ></el-input>
        </el-form-item>
        <el-form-item label="학생에게 공개">
          <el-switch v-model="form.visible"></el-switch>
        </el-form-item>

        <el-form-item label="번호로 문제 추가">
          <el-input
            v-model="numberInput"
            placeholder="예: 1-10, 15"
            @keyup.enter.native="addByNumbers"
          >
            <el-button slot="append" @click="addByNumbers">추가</el-button>
          </el-input>
        </el-form-item>
        <el-form-item label="검색해서 문제 추가">
          <el-select
            v-model="searched"
            filterable
            placeholder="번호 또는 제목"
            class="problem-search"
            @change="addSearched"
          >
            <el-option
              v-for="problem in selectableProblems"
              :key="problem._id"
              :label="problem._id + '  ' + problem.title"
              :value="problem._id"
            ></el-option>
          </el-select>
        </el-form-item>
      </el-form>

      <p class="selected-count">담은 문제 {{ form.problem_ids.length }}개</p>
      <el-table
        :data="selectedProblems"
        empty-text="담은 문제가 없습니다."
        max-height="400"
      >
        <el-table-column label="순서" width="70">
          <template slot-scope="{ $index }">{{ $index + 1 }}</template>
        </el-table-column>
        <el-table-column label="번호" prop="_id" width="140"> </el-table-column>
        <el-table-column label="제목">
          <template slot-scope="{ row }">
            {{ row.title }}
            <el-tag v-if="row.visible === false" type="info" size="mini">
              비공개
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="관리" width="190">
          <template slot-scope="{ $index }">
            <el-button
              size="mini"
              :disabled="$index === 0"
              @click="move($index, -1)"
              >↑</el-button
            >
            <el-button
              size="mini"
              :disabled="$index === form.problem_ids.length - 1"
              @click="move($index, 1)"
              >↓</el-button
            >
            <el-button size="mini" type="danger" @click="remove($index)">
              빼기
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="actions">
        <el-button type="primary" :loading="saving" @click="save">
          {{ form.id ? "수정 저장" : "문제집 생성" }}
        </el-button>
        <el-button v-if="form.id" @click="goList">취소</el-button>
      </div>
    </Panel>
  </div>
</template>

<script>
import api from "../../api"

const PAGE_SIZE = 250

const emptyForm = () => ({
  id: null,
  title: "",
  description: "",
  visible: true,
  problem_ids: [],
})

export default {
  name: "ProblemSetManagement",
  data() {
    return {
      form: emptyForm(),
      numberInput: "",
      searched: "",
      problems: [],
      saving: false,
    }
  },
  computed: {
    problemMap() {
      return new Map(this.problems.map((problem) => [problem._id, problem]))
    },
    selectedProblems() {
      return this.form.problem_ids.map(
        (id) => this.problemMap.get(id) || { _id: id, title: "" },
      )
    },
    selectableProblems() {
      const selected = new Set(this.form.problem_ids)
      return this.problems.filter((problem) => !selected.has(problem._id))
    },
  },
  watch: {
    $route() {
      this.init()
    },
  },
  mounted() {
    this.loadProblems()
    this.init()
  },
  methods: {
    async loadProblems() {
      const problems = []
      let total = 0
      do {
        const res = await api.getProblemList({
          offset: problems.length,
          limit: PAGE_SIZE,
        })
        const { results, total: count } = res.data.data
        if (!results.length) break
        problems.push(...results)
        total = count
      } while (problems.length < total)
      this.problems = problems.sort((a, b) => a._id - b._id)
    },
    // 생성 화면이면 빈 입력칸, 수정 화면이면 기존 문제집을 불러온다
    async init() {
      this.form = emptyForm()
      this.numberInput = ""
      const id = this.$route.params.problemSetId
      if (!id) return
      const res = await api.getProblemSet(id)
      if (this.$route.params.problemSetId !== id) return
      const { title, description, visible, problem_ids } = res.data.data
      this.form = { id: Number(id), title, description, visible, problem_ids }
    },
    addIds(ids) {
      this.form.problem_ids = [...new Set([...this.form.problem_ids, ...ids])]
    },
    addByNumbers() {
      const ids = []
      const missing = []
      this.numberInput
        .split(",")
        .map((token) => token.trim())
        .filter(Boolean)
        .forEach((token) => {
          const range = token.match(/^(\d+)(?:\s*[-~]\s*(\d+))?$/)
          const from = range && Number(range[1])
          const to = range && Number(range[2] || range[1])
          const found = range
            ? this.problems.filter(({ _id }) => _id >= from && _id <= to)
            : []
          if (found.length) ids.push(...found.map((problem) => problem._id))
          else missing.push(token)
        })
      this.addIds(ids)
      this.numberInput = missing.join(", ")
      if (missing.length) {
        this.$error("없는 문제 번호입니다: " + missing.join(", "))
      }
    },
    addSearched(id) {
      this.addIds([id])
      this.searched = ""
    },
    move(index, step) {
      const ids = [...this.form.problem_ids]
      const [id] = ids.splice(index, 1)
      ids.splice(index + step, 0, id)
      this.form.problem_ids = ids
    },
    remove(index) {
      this.form.problem_ids.splice(index, 1)
    },
    goList() {
      this.$router.push({ name: "problem-set-list" })
    },
    async save() {
      if (!this.form.title.trim()) {
        this.$error("제목을 입력해 주세요.")
        return
      }
      const { id, ...data } = this.form
      this.saving = true
      try {
        if (id) await api.editProblemSet({ id, ...data })
        else await api.createProblemSet(data)
        this.goList()
      } finally {
        this.saving = false
      }
    },
  },
}
</script>

<style scoped lang="less">
.problem-search {
  width: 100%;
}

.selected-count {
  margin-bottom: 8px;
  font-weight: 600;
}

.actions {
  margin-top: 16px;
}
</style>
