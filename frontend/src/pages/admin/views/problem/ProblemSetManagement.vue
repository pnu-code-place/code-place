<template>
  <div class="view">
    <Panel
      :title="form.id ? $t('m.ProblemSet_Edit') : $t('m.Create_ProblemSet')"
    >
      <el-form label-position="top" @submit.native.prevent>
        <el-form-item :label="$t('m.Title')" required>
          <el-input v-model="form.title" maxlength="128"></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.ProblemSet_Description')">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            maxlength="1000"
          ></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.Visible')">
          <el-switch v-model="form.visible"></el-switch>
        </el-form-item>

        <el-form-item :label="$t('m.ProblemSet_Add_Problem')">
          <div class="add-problem-row">
            <el-input
              v-model="numberInput"
              :placeholder="$t('m.ProblemSet_Number_Placeholder')"
              @keyup.enter.native="addByNumbers"
            >
              <el-button slot="append" @click="addByNumbers">{{
                $t("m.Add")
              }}</el-button>
            </el-input>
            <el-select
              v-model="searched"
              filterable
              :placeholder="$t('m.ProblemSet_Search_Placeholder')"
              @change="addSearched"
            >
              <el-option
                v-for="problem in selectableProblems"
                :key="problem._id"
                :label="problem._id + '  ' + problem.title"
                :value="problem._id"
              ></el-option>
            </el-select>
          </div>
        </el-form-item>
      </el-form>

      <p class="selected-count">
        {{
          $t("m.ProblemSet_Selected_Count", { count: form.problem_ids.length })
        }}
      </p>
      <el-table
        ref="table"
        row-key="_id"
        :data="selectedProblems"
        :empty-text="$t('m.ProblemSet_Selected_Empty')"
        max-height="400"
      >
        <el-table-column width="55">
          <i
            class="el-icon-fa-bars drag-handle"
            :title="$t('m.ProblemSet_Drag_Hint')"
          ></i>
        </el-table-column>
        <el-table-column :label="$t('m.ProblemSet_Order')" width="70">
          <template slot-scope="{ $index }">{{ $index + 1 }}</template>
        </el-table-column>
        <el-table-column
          :label="$t('m.ProblemSet_Number')"
          prop="_id"
          width="140"
        >
        </el-table-column>
        <el-table-column :label="$t('m.Title')">
          <template slot-scope="{ row }">
            {{ row.title }}
            <el-tag v-if="row.visible === false" type="info" size="mini">
              {{ $t("m.ProblemSet_Private") }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="$t('m.ProblemSet_Active')" width="100">
          <template slot-scope="{ row }">
            <el-switch
              :value="!form.inactive_problem_ids.includes(row._id)"
              @change="setActive(row._id, $event)"
            ></el-switch>
          </template>
        </el-table-column>
        <el-table-column :label="$t('m.ProblemList_Operation')" width="180">
          <div slot-scope="{ row, $index }">
            <icon-btn
              v-if="row.id"
              :name="$t('m.ProblemSet_Preview')"
              icon="eye"
              @click.native="preview(row)"
            ></icon-btn>
            <icon-btn
              v-if="form.id && row.id"
              :name="$t('m.Icon_Edit')"
              icon="edit"
              @click.native="editProblem(row.id)"
            ></icon-btn>
            <icon-btn
              :name="$t('m.ProblemSet_Remove')"
              icon="trash"
              @click.native="remove($index)"
            ></icon-btn>
          </div>
        </el-table-column>
      </el-table>

      <div class="actions">
        <el-button v-if="form.id" @click="goList">{{
          $t("m.ProblemSet_Cancel")
        }}</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          {{
            form.id ? $t("m.ProblemSet_Save_Edit") : $t("m.Create_ProblemSet")
          }}
        </el-button>
      </div>
    </Panel>
    <el-dialog
      :title="$t('m.ProblemSet_Preview_Title')"
      width="80%"
      :visible.sync="previewDialogVisible"
    >
      <problem-preview
        v-if="previewProblemData"
        :problem="previewProblemData"
      ></problem-preview>
    </el-dialog>
  </div>
</template>

<script>
import Sortable from "sortablejs"
import api from "../../api"
import ProblemPreview from "./ProblemPreview.vue"

const PAGE_SIZE = 250

const emptyForm = () => ({
  id: null,
  title: "",
  description: "",
  visible: true,
  problem_ids: [],
  inactive_problem_ids: [],
})

export default {
  name: "ProblemSetManagement",
  components: {
    ProblemPreview,
  },
  data() {
    return {
      form: emptyForm(),
      savedForm: "",
      numberInput: "",
      searched: "",
      problems: [],
      saving: false,
      previewDialogVisible: false,
      previewProblemData: null,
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
    this.sortable = Sortable.create(
      this.$refs.table.$el.querySelector(".el-table__body-wrapper tbody"),
      {
        handle: ".drag-handle",
        animation: 150,
        onEnd: this.handleDragEnd,
      },
    )
  },
  beforeDestroy() {
    this.sortable.destroy()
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
      const data = res.data.data
      this.form = {
        id: Number(id),
        title: data.title,
        description: data.description,
        visible: data.visible,
        problem_ids: data.problem_ids,
        inactive_problem_ids: data.inactive_problem_ids,
      }
      this.savedForm = JSON.stringify(this.form)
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
        this.$error(
          this.$t("m.ProblemSet_Missing_Numbers", {
            numbers: missing.join(", "),
          }),
        )
      }
    },
    addSearched(id) {
      this.addIds([id])
      this.searched = ""
    },
    handleDragEnd({ item, oldIndex, newIndex }) {
      if (oldIndex === newIndex) return
      // Sortable이 옮긴 DOM을 되돌리고, 데이터 순서를 바꿔 Vue가 다시 그리게 한다
      const tbody = item.parentNode
      tbody.removeChild(item)
      tbody.insertBefore(item, tbody.children[oldIndex] || null)
      const ids = [...this.form.problem_ids]
      ids.splice(newIndex, 0, ...ids.splice(oldIndex, 1))
      this.form.problem_ids = ids
    },
    setActive(id, active) {
      const inactive = this.form.inactive_problem_ids.filter((i) => i !== id)
      this.form.inactive_problem_ids = active ? inactive : [...inactive, id]
    },
    preview(problem) {
      this.previewProblemData = problem
      this.previewDialogVisible = true
    },
    async editProblem(problemId) {
      const problemSetId = this.form.id
      if (JSON.stringify(this.form) !== this.savedForm) {
        try {
          await this.$confirm(
            this.$t("m.ProblemSet_Unsaved_Content"),
            this.$t("m.ProblemSet_Unsaved_Title"),
            {
              type: "warning",
              confirmButtonText: this.$t("m.ProblemSet_Unsaved_Confirm"),
              cancelButtonText: this.$t("m.ProblemSet_Cancel"),
            },
          )
        } catch (e) {
          return
        }
      }
      this.$router.push({
        name: "edit-problem",
        params: { problemId },
        query: { problemSetId },
      })
    },
    remove(index) {
      const [id] = this.form.problem_ids.splice(index, 1)
      this.setActive(id, true)
    },
    goList() {
      this.$router.push({ name: "problem-set-list" })
    },
    async save() {
      if (!this.form.title.trim()) {
        this.$error(this.$t("m.ProblemSet_Title_Required"))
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
.add-problem-row {
  display: flex;
  gap: 12px;

  > * {
    flex: 1;
    min-width: 0;
  }
}

.drag-handle {
  cursor: move;
  color: #909399;
}

.selected-count {
  margin-bottom: 8px;
  font-weight: 600;
}

.actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
