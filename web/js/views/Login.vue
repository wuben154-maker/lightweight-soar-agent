<template>
  <div class="login-wrap">
    <div class="login-card">
      <h1>SOAR 控制台登录</h1>
      <el-form @submit.prevent="submit">
        <el-form-item>
          <el-input v-model="username" placeholder="用户名" size="large" clearable />
        </el-form-item>
        <el-form-item>
          <el-input v-model="password" type="password" placeholder="密码" size="large" show-password @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" size="large" style="width:100%;" :loading="loading" @click="submit">登录</el-button>
        <p style="color:#94a3b8; font-size:12px; margin-top:16px; text-align:center;">
          请使用管理员分配的账号登录
        </p>
      </el-form>
    </div>
  </div>
</template>

<script>
import { ref } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api } from '/static/js/api.js';
import { auth } from '/static/js/auth.js';

export default {
  setup() {
    const username = ref('');
    const password = ref('');
    const loading = ref(false);

    async function submit() {
      if (!username.value || !password.value) {
        ElMessage.warning('请填写用户名与密码');
        return;
      }
      loading.value = true;
      try {
        const res = await api.login(username.value, password.value);
        const token = res.access_token || res.token;
        if (!token) {
          ElMessage.error('登录响应缺少 token');
          return;
        }
        auth.setToken(token);
        let user = { name: username.value, roles: ['analyst'] };
        try {
          const me = await api.me();
          if (me && me.username) user = { name: me.username, roles: [me.role || 'analyst'] };
        } catch (_) { /* ignore */ }
        auth.setUser(user);
        ElMessage.success('登录成功');
        const back = new URLSearchParams(location.search).get('back');
        const redirect = back ? decodeURIComponent(back) : '/#/dashboard';
        location.href = redirect;
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    return { username, password, loading, submit };
  },
};
</script>

<style scoped>
.login-wrap {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #1e3a8a, #0f172a);
}
.login-card {
  width: 360px;
  background: #fff;
  padding: 32px;
  border-radius: 10px;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.25);
}
.login-card h1 {
  margin: 0 0 24px;
  text-align: center;
  font-size: 20px;
}
</style>
