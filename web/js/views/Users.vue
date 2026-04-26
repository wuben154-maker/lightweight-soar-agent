<template>
  <soar-layout title="用户管理">
    <div class="panel">
      <div class="filters" style="justify-content:space-between;">
        <span style="color:var(--el-text-color-secondary); font-size:13px;">用户列表 · admin 专属</span>
        <el-button type="primary" size="small" @click="openCreate">+ 新建用户</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="username" label="用户名" width="160" />
        <el-table-column prop="email" label="邮箱" min-width="200" />
        <el-table-column prop="role" label="角色" width="120">
          <template #default="s">
            <el-tag :type="s.row.role === 'admin' ? 'danger' : 'success'" size="small">
              {{ s.row.role }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="enabled" label="状态" width="100">
          <template #default="s">
            <el-tag :type="s.row.enabled ? 'success' : 'info'" size="small">
              {{ s.row.enabled ? '启用' : '禁用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后登录" width="170">
          <template #default="s">{{ fmt.ts(s.row.last_login_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="s">
            <el-button size="small" type="primary" text @click="openEdit(s.row)">编辑</el-button>
            <el-button
              size="small"
              type="danger"
              text
              :disabled="s.row.username === currentUsername"
              @click="confirmDelete(s.row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 创建/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogMode === 'create' ? '新建用户' : '编辑用户'" width="480px" append-to-body>
      <el-form ref="formRef" :model="form" label-width="80px">
        <el-form-item label="用户名" required>
          <el-input v-model="form.username" :disabled="dialogMode === 'edit'" />
        </el-form-item>
        <el-form-item v-if="dialogMode === 'create'" label="密码" required>
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="form.email" type="email" />
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="form.role">
            <el-option label="admin" value="admin" />
            <el-option label="analyst" value="analyst" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch v-model="form.enabled" active-text="启用" inactive-text="禁用" />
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
import { api, fmt } from '/static/js/api.js';
import { auth } from '/static/js/auth.js';

export default {
  setup() {
    const rows = ref([]);
    const loading = ref(false);
    const dialogVisible = ref(false);
    const dialogMode = ref('create');
    const saving = ref(false);
    const formRef = ref(null);
    const currentUsername = ref('');

    const form = reactive({
      id: null,
      username: '',
      password: '',
      email: '',
      role: 'analyst',
      enabled: true,
    });

    async function load() {
      loading.value = true;
      try {
        rows.value = await api.users();
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    function openCreate() {
      dialogMode.value = 'create';
      Object.assign(form, { id: null, username: '', password: '', email: '', role: 'analyst', enabled: true });
      dialogVisible.value = true;
    }

    function openEdit(row) {
      dialogMode.value = 'edit';
      Object.assign(form, {
        id: row.id,
        username: row.username,
        password: '',
        email: row.email || '',
        role: row.role,
        enabled: row.enabled,
      });
      dialogVisible.value = true;
    }

    async function submitForm() {
      if (dialogMode.value === 'create') {
        if (!form.username || !form.password) {
          ElMessage.warning('用户名和密码不能为空');
          return;
        }
        try {
          saving.value = true;
          await api.createUser({
            username: form.username,
            password: form.password,
            email: form.email || undefined,
            role: form.role,
          });
          ElMessage.success('用户创建成功');
          dialogVisible.value = false;
          load();
        } catch (e) {
          console.error(e);
        } finally {
          saving.value = false;
        }
      } else {
        const update = { email: form.email, role: form.role, enabled: form.enabled };
        try {
          saving.value = true;
          await api.updateUser(form.id, update);
          ElMessage.success('用户更新成功');
          dialogVisible.value = false;
          load();
        } catch (e) {
          console.error(e);
        } finally {
          saving.value = false;
        }
      }
    }

    async function confirmDelete(row) {
      try {
        await ElMessageBox.confirm(
          `确认删除用户 "${row.username}"？此操作不可恢复。`,
          '删除用户',
          { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
        );
        await api.deleteUser(row.id);
        ElMessage.success('用户已删除');
        load();
      } catch (e) {
        if (e !== 'cancel') console.error(e);
      }
    }

    onMounted(async () => {
      const user = auth.getUser();
      currentUsername.value = user?.username || '';
      load();
    });

    return {
      rows,
      loading,
      dialogVisible,
      dialogMode,
      saving,
      formRef,
      form,
      currentUsername,
      openCreate,
      openEdit,
      submitForm,
      confirmDelete,
      fmt,
    };
  },
};
</script>
