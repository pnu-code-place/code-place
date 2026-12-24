<template>
  <div class="view">
    <Panel :title="$t('m.ProblemSet_List')">
      <div slot="header">
        <el-input
          v-model="keyword"
          prefix-icon="el-icon-search"
          placeholder="Keywords"
        >
        </el-input>
      </div>
      <el-table
        v-loading="loading"
        element-loading-text="loading"
        :data="filteredProblemSets"
        :empty-text="$t('m.ProblemSet_Empty')"
        style="width: 100%"
      >
        <el-table-column width="100" prop="id" label="ID"></el-table-column>
        <el-table-column
          prop="title"
          :label="$t('m.ProblemSet_Name')"
        ></el-table-column>
        <el-table-column width="150" :label="$t('m.ProblemSet_Problem_Count')">
          <template slot-scope="{ row }">
            {{ row.problem_ids.length }}
            <span v-if="row.inactive_problem_ids.length">
              {{
                $t("m.ProblemSet_Inactive_Count", {
                  count: row.inactive_problem_ids.length,
                })
              }}
            </span>
          </template>
        </el-table-column>
        <el-table-column
          prop="created_by.username"
          :label="$t('m.ProblemList_Author')"
        >
        </el-table-column>
        <el-table-column
          width="250"
          prop="create_time"
          :label="$t('m.ProblemList_Create_Time')"
        >
          <template slot-scope="{ row }">
            {{ row.create_time | localtime }}
          </template>
        </el-table-column>
        <el-table-column
          width="150"
          prop="visible"
          :label="$t('m.ProblemList_Visible')"
        >
          <template slot-scope="{ row }">
            <el-switch
              v-model="row.visible"
              active-text=""
              inactive-text=""
              @change="updateVisible(row)"
            >
            </el-switch>
          </template>
        </el-table-column>
        <el-table-column
          fixed="right"
          width="150"
          :label="$t('m.ProblemList_Operation')"
        >
          <div slot-scope="{ row }">
            <icon-btn
              :name="$t('m.Icon_Edit')"
              icon="edit"
              @click.native="edit(row)"
            ></icon-btn>
            <icon-btn
              :name="$t('m.Icon_Delete')"
              icon="trash"
              @click.native="destroy(row)"
            ></icon-btn>
          </div>
        </el-table-column>
      </el-table>
      <div class="panel-options">
        <el-button
          type="primary"
          size="small"
          icon="el-icon-plus"
          @click="goCreate"
          >{{ $t("m.Button_Create") }}
        </el-button>
      </div>
    </Panel>
  </div>
</template>

<script>
import api from "../../api"

export default {
  name: "ProblemSetList",
  data() {
    return {
      problemSets: [],
      keyword: "",
      loading: true,
    }
  },
  computed: {
    filteredProblemSets() {
      const keyword = this.keyword.trim().toLowerCase()
      if (!keyword) return this.problemSets
      return this.problemSets.filter((problemSet) =>
        problemSet.title.toLowerCase().includes(keyword),
      )
    },
  },
  mounted() {
    this.load()
  },
  methods: {
    async load() {
      try {
        const res = await api.getProblemSetList()
        this.problemSets = res.data.data
      } finally {
        this.loading = false
      }
    },
    goCreate() {
      this.$router.push({ name: "create-problem-set" })
    },
    // 공개 여부만 바꿔 저장한다. 실패하면 스위치를 원래대로 돌린다
    async updateVisible(problemSet) {
      const { id, title, description, visible } = problemSet
      try {
        await api.editProblemSet({
          id,
          title,
          description,
          visible,
          problem_ids: problemSet.problem_ids,
          inactive_problem_ids: problemSet.inactive_problem_ids,
        })
      } catch (e) {
        problemSet.visible = !visible
      }
    },
    edit(problemSet) {
      this.$router.push({
        name: "edit-problem-set",
        params: { problemSetId: problemSet.id },
      })
    },
    async destroy(problemSet) {
      try {
        await this.$confirm(
          this.$t("m.ProblemSet_Delete_Content", { title: problemSet.title }),
          this.$t("m.ProblemSet_Delete_Title"),
          {
            type: "warning",
            confirmButtonText: this.$t("m.ProblemSet_Delete_Confirm"),
            cancelButtonText: this.$t("m.ProblemSet_Cancel"),
          },
        )
      } catch (e) {
        return
      }
      await api.deleteProblemSet(problemSet.id)
      await this.load()
    },
  },
}
</script>
