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
            placeholder="예: 8000-8028, 1115"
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
        <el-button v-if="form.id" @click="reset">취소</el-button>
      </div>
    </Panel>

    <Panel title="문제집 목록">
      <el-table
        v-loading="loading"
        :data="problemSets"
        empty-text="등록된 문제집이 없습니다."
      >
        <el-table-column label="제목" prop="title"></el-table-column>
        <el-table-column label="문제 수" width="100">
          <template slot-scope="{ row }">
            {{ row.problem_ids.length }}
          </template>
        </el-table-column>
        <el-table-column label="공개" width="100">
          <template slot-scope="{ row }">
            <el-tag :type="row.visible ? 'success' : 'info'" size="small">
              {{ row.visible ? "공개" : "비공개" }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="관리" width="170">
          <template slot-scope="{ row }">
            <el-button size="mini" @click="edit(row)">수정</el-button>
            <el-button size="mini" type="danger" @click="destroy(row)">
              삭제
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </Panel>
  </div>
</template>

<script>
import api from "../../api"

const PAGE_SIZE = 250 // 문제 목록 API의 최대 limit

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
      problemSets: [],
      loading: true,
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
  mounted() {
    this.loadProblems()
    this.loadProblemSets()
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
      this.problems = problems.sort((a, b) =>
        a._id.localeCompare(b._id, undefined, { numeric: true }),
      )
    },
    async loadProblemSets() {
      try {
        const res = await api.getProblemSetList()
        this.problemSets = res.data.data
      } finally {
        this.loading = false
      }
    },
    addIds(ids) {
      this.form.problem_ids = [...new Set([...this.form.problem_ids, ...ids])]
    },
    // "8000-8028, 1115" 형식. 번호 범위에서 없는 번호는 건너뛴다
    addByNumbers() {
      const ids = []
      const missing = []
      this.numberInput
        .split(",")
        .map((token) => token.trim())
        .filter(Boolean)
        .forEach((token) => {
          if (this.problemMap.has(token)) {
            ids.push(token)
            return
          }
          const range = token.match(/^(\d+)\s*[-~]\s*(\d+)$/)
          const found = range
            ? this.problems.filter(
                ({ _id }) =>
                  /^\d+$/.test(_id) &&
                  Number(_id) >= Number(range[1]) &&
                  Number(_id) <= Number(range[2]),
              )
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
    reset() {
      this.form = emptyForm()
      this.numberInput = ""
    },
    edit(problemSet) {
      const { id, title, description, visible, problem_ids } = problemSet
      this.form = {
        id,
        title,
        description,
        visible,
        problem_ids: [...problem_ids],
      }
      window.scrollTo(0, 0)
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
        this.reset()
        await this.loadProblemSets()
      } finally {
        this.saving = false
      }
    },
    async destroy(problemSet) {
      try {
        await this.$confirm(
          `"${problemSet.title}" 문제집을 삭제할까요? 문제는 삭제되지 않습니다.`,
          "문제집 삭제",
          {
            type: "warning",
            confirmButtonText: "삭제",
            cancelButtonText: "취소",
          },
        )
      } catch (e) {
        return
      }
      await api.deleteProblemSet(problemSet.id)
      if (this.form.id === problemSet.id) this.reset()
      await this.loadProblemSets()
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
