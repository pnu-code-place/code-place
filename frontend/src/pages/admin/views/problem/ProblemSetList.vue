<template>
  <div class="view">
    <Panel :title="$t('m.ProblemSet_List')">
      <el-table
        v-loading="loading"
        :data="problemSets"
        empty-text="등록된 문제집이 없습니다."
      >
        <el-table-column label="제목" prop="title"></el-table-column>
        <el-table-column label="문제 수" width="100">
          <template slot-scope="{ row }">
            {{ row.problem_ids.length }}
            <span v-if="row.inactive_problem_ids.length">
              (비활성 {{ row.inactive_problem_ids.length }})
            </span>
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

export default {
  name: "ProblemSetList",
  data() {
    return {
      problemSets: [],
      loading: true,
    }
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
    edit(problemSet) {
      this.$router.push({
        name: "edit-problem-set",
        params: { problemSetId: problemSet.id },
      })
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
      await this.load()
    },
  },
}
</script>
