<template>
  <soar-layout title="系统配置">
    <div class="panel">
      <div class="filters" style="justify-content:space-between;">
        <span style="color:var(--el-text-color-secondary); font-size:13px;">系统配置项 · admin 专属</span>
        <el-button type="primary" size="small" @click="openCreate">+ 新建配置项</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe>
        <el-table-column prop="key" label="配置键" width="240" />
        <el-table-column prop="value" label="配置值" min-width="200">
          <template #default="s">
            <span v-if="s.row.type === 'bool'">
              <el-tag :type="s.row.value === 'true' ? 'success' : 'info'" size="small">
                {{ s.row.value === 'true' ? 'true' : 'false' }}
              </el-tag>
            </span>
            <span v-else-if="s.row.type === 'json'" class="json-preview">{{ truncateJson(s.row.value) }}</span>
            <span v-else>{{ s.row.value }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="type" label="类型" width="90">
          <template #default="s"><el-tag size="small">{{ s.row.type }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="description" label="说明" min-width="200" show-overflow-tooltip />
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="s">
            <el-button size="small" type="primary" text @click="openEdit(s.row)">编辑</el-button>
            <el-button size="small" type="danger" text @click="confirmDelete(s.row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 创建/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogMode === 'create' ? '新建配置项' : '编辑配置项'" width="520px" append-to-body>
      <el-form ref="formRef" :model="form" label-width="80px">
        <el-form-item label="配置键" required>
          <el-input v-model="form.key" :disabled="dialogMode === 'edit'" placeholder="如 denoise.auto_threshold" />
        </el-form-item>
        <el-form-item label="配置值" required>
          <el-input v-model="form.value" type="textarea" :rows="3" placeholder="配置值" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.type" style="width:200px;">
            <el-option label="字符串 (str)" value="str" />
            <el-option label="整数 (int)" value="int" />
            <el-option label="布尔 (bool)" value="bool" />
            <el-option label="JSON (json)" value="json" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="form.description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitForm">
          {{ dialogMode === 'create' ? '创建' : '保存' }}
        </el-button>
      </template>
    </el-dialog>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api } from '/static/js/api.js';

export default {
  setup() {
    const rows = ref([]);
    const loading = ref(false);
    const dialogVisible = ref(false);
    const dialogMode = ref('create');
    const saving = ref(false);
    const formRef = ref(null);

    const form = reactive({
      key: '',
      value: '',
      type: 'str',
      description: '',
    });

    function truncateJson(val) {
      try {
        const obj = JSON.parse(val);
        const str = JSON.stringify(obj);
        return str.length > 60 ? str.slice(0, 60) + '...' : str;
      } catch {
        return val;
      }
    }

    async function load() {
      loading.value = true;
      try {
        rows.value = await api.systemConfigs();
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    function openCreate() {
      dialogMode.value = 'create';
      Object.assign(form, { key: '', value: '', type: 'str', description: '' });
      dialogVisible.value = true;
    }

    function openEdit(row) {
      dialogMode.value = 'edit';
      Object.assign(form, {
        key: row.key,
        value: row.value,
        type: row.type,
        description: row.description || '',
      });
      dialogVisible.value = true;
    }

    async function submitForm() {
      if (!form.key || !form.value) {
        ElMessage.warning('配置键和值不能为空');
        return;
      }
      if (form.type === 'json') {
        try { JSON.parse(form.value); }
        catch { ElMessage.error('JSON 格式不合法'); return; }
      }
      if (form.type === 'int' && isNaN(Number(form.value))) {
        ElMessage.error('整数格式不合法'); return;
      }

      try {
        saving.value = true;
        await api.setSystemConfig(form.key, {
          value: form.value,
          type: form.type,
          description: form.description || undefined,
        });
        ElMessage.success(dialogMode.value === 'create' ? '配置项创建成功' : '配置项已更新');
        dialogVisible.value = false;
        load();
      } catch (e) {
        console.error(e);
      } finally {
        saving.value = false;
      }
    }

    async function confirmDelete(row) {
      try {
        await ElMessageBox.confirm(
          `确认删除配置项 "${row.key}"？`,
          '删除确认',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
        );
        await api.deleteSystemConfig(row.key);
        ElMessage.success('配置项已删除');
        load();
      } catch (e) {
        if (e !== 'cancel') console.error(e);
      }
    }

    onMounted(load);

    return {
      rows,
      loading,
      dialogVisible,
      dialogMode,
      saving,
      formRef,
      form,
      truncateJson,
      openCreate,
      openEdit,
      submitForm,
      confirmDelete,
    };
  },
};
</script>
