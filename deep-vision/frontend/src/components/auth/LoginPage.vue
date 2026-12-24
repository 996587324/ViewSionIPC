<template>
  <div class="login-page">
    <div class="ambient ambient-one" aria-hidden="true"></div>
    <div class="ambient ambient-two" aria-hidden="true"></div>
    <header class="login-header">
      <a class="brand" href="/" aria-label="视觉训练平台首页">
        <span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 32 32" fill="none"><path d="M11 5H5v6M21 5h6v6M5 21v6h6M27 21v6h-6" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/><path d="M8 16s3-5 8-5 8 5 8 5-3 5-8 5-8-5-8-5Z" stroke="currentColor" stroke-width="1.8"/><circle cx="16" cy="16" r="2.8" fill="currentColor"/></svg></span>
        <span>视觉<span class="brand-accent">训练平台</span><small>数据标注 · 模型训练 · 视觉推理</small></span>
      </a>
      <span class="header-caption">让每一次看见，都有价值</span>
    </header>

    <main class="login-main">
      <section class="intro" aria-labelledby="intro-title">
        <div class="eyebrow"><span></span> VISION · INTELLIGENCE · POSSIBILITY</div>
        <h1 id="intro-title">从看见，<br />到<span>理解世界。</span></h1>
        <p class="intro-description">连接数据、模型与应用<br />让视觉 AI 的每一步，都更简单。</p>

        <div class="vision-art" aria-hidden="true">
          <div class="art-orbit orbit-one"></div><div class="art-orbit orbit-two"></div>
          <svg class="scene" viewBox="0 0 520 270" fill="none">
            <defs>
              <linearGradient id="vision-glass" x1="120" y1="40" x2="420" y2="240" gradientUnits="userSpaceOnUse"><stop stop-color="white" stop-opacity=".96"/><stop offset="1" stop-color="#ecf4ff" stop-opacity=".8"/></linearGradient>
              <linearGradient id="vision-landscape" x1="175" y1="100" x2="350" y2="215" gradientUnits="userSpaceOnUse"><stop stop-color="#a4c9fb"/><stop offset="1" stop-color="#d6e8ff"/></linearGradient>
              <linearGradient id="vision-scan" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#60a5fa" stop-opacity="0"/><stop offset="1" stop-color="#60a5fa" stop-opacity=".2"/></linearGradient>
              <pattern id="vision-dots" width="18" height="18" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#b8d1f2"/></pattern>
            </defs>
            <rect x="32" y="18" width="442" height="226" fill="url(#vision-dots)" opacity=".65"/>
            <path d="m96 220 167 35 176-47-167-34-176 46Z" fill="#cfdef3" opacity=".35"/>
            <rect x="108" y="35" width="310" height="190" rx="16" fill="url(#vision-glass)" stroke="white" stroke-width="2"/>
            <path d="M108 67h310" stroke="#dce7f6"/>
            <circle cx="125" cy="51" r="3" fill="#8fb8ef"/><circle cx="136" cy="51" r="3" fill="#bbd1ef"/><circle cx="147" cy="51" r="3" fill="#d5e2f3"/>
            <rect x="299" y="48" width="100" height="6" rx="3" fill="#dfebf9"/>
            <rect x="126" y="84" width="274" height="123" rx="8" fill="#f0f6ff"/>
            <path d="m126 185 68-64 57 44 62-62 87 78v26H126v-22Z" fill="url(#vision-landscape)"/>
            <path d="m126 203 90-58 74 62H126v-4Z" fill="#b0cff7" opacity=".65"/>
            <circle cx="355" cy="112" r="13" fill="#d0e2fc"/>
            <rect x="165" y="109" width="86" height="81" rx="4" stroke="#4c8ee8" stroke-width="1.5" stroke-dasharray="5 4"/>
            <rect x="286" y="92" width="81" height="99" rx="4" stroke="#77a8ec" stroke-width="1.5"/>
            <path d="M157 119v-18h18M241 101h18v18M157 180v18h18M241 198h18v-18" stroke="#377ee0" stroke-width="2.5" stroke-linecap="round"/>
            <rect x="127" y="102" width="272" height="57" fill="url(#vision-scan)"/>
            <path d="M127 159h272" stroke="#73acf5" stroke-width="1.5"/>
            <path d="M81 98h27M418 170h35" stroke="#a0bee7" stroke-dasharray="4 4"/>
            <circle cx="78" cy="98" r="4" fill="#70a5ee"/><circle cx="456" cy="170" r="4" fill="#70a5ee"/>
          </svg>
          <div class="art-label label-dataset"><el-icon><Files /></el-icon><span>数据标注<small>让数据更有价值</small></span></div>
          <div class="art-label label-model"><span class="mini-check"><el-icon><Check /></el-icon></span><span>模型训练<small>把想法变为能力</small></span></div>
        </div>
        <div class="feature-list"><span><el-icon><Picture /></el-icon>数据标注</span><i></i><span><el-icon><Cpu /></el-icon>模型训练</span><i></i><span><el-icon><VideoCamera /></el-icon>实时推理</span></div>
      </section>

      <section class="login-card" aria-labelledby="login-title" :aria-busy="checking || submitting">
        <div class="card-heading">
          <span class="card-eyebrow">WELCOME BACK</span>
          <h2 id="login-title">欢迎回来</h2>
          <p>登录你的视觉智能工作台</p>
        </div>
        <div v-if="checking" class="checking-state" role="status"><el-icon class="is-loading"><Loading /></el-icon>正在检查登录状态…</div>
        <el-form v-else class="login-form" @submit.prevent="submit" :disabled="submitting" label-position="top">
          <el-form-item label="账号" for="login-username">
            <el-input id="login-username" :model-value="username" @update:model-value="updateUsername" placeholder="请输入账号" autocomplete="username" maxlength="64" size="large" :prefix-icon="User" />
          </el-form-item>
          <el-form-item label="密码" for="login-password">
            <el-input id="login-password" :model-value="password" @update:model-value="updatePassword" placeholder="请输入密码" type="password" show-password autocomplete="current-password" maxlength="256" size="large" :prefix-icon="Lock" @keydown="checkCapsLock" @keyup="checkCapsLock" @blur="capsLock = false" />
          </el-form-item>
          <div class="form-options"><el-checkbox v-model="rememberAccount">记住账号</el-checkbox><span>欢迎使用视觉训练平台</span></div>
          <div class="message-space" aria-live="polite">
            <p v-if="localError || error" class="form-error" role="alert"><el-icon><WarningFilled /></el-icon>{{ localError || error }}</p>
            <p v-else-if="capsLock" class="caps-warning">大写锁定已开启</p>
          </div>
          <el-button class="login-button" type="primary" native-type="submit" :loading="submitting" :disabled="submitting" size="large"><span>{{ submitting ? '正在登录…' : '登 录' }}</span><el-icon v-if="!submitting"><Right /></el-icon></el-button>
        </el-form>
        <div class="card-note"><el-icon><Lock /></el-icon><span>账号由平台管理员统一管理</span></div>
      </section>
    </main>
    <footer class="login-footer"><span>视觉训练平台</span><span class="footer-dot">·</span><span>数据驱动视觉，智能创造价值</span></footer>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { User, Lock, Right, Files, Check, Picture, Cpu, VideoCamera, WarningFilled, Loading } from '@element-plus/icons-vue'
const props = defineProps({ username: String, password: String, error: String, checking: Boolean, submitting: Boolean })
const emit = defineEmits(['update:username', 'update:password', 'submit'])
const rememberAccount = ref(false)
const localError = ref('')
const capsLock = ref(false)
const updateUsername = value => { localError.value = ''; emit('update:username', value) }
const updatePassword = value => { localError.value = ''; emit('update:password', value) }
const checkCapsLock = event => { capsLock.value = event.getModifierState?.('CapsLock') || false }
const submit = () => {
  if (props.checking || props.submitting) return
  if (!props.username?.trim()) { localError.value = '请输入账号'; return }
  if (!props.password) { localError.value = '请输入密码'; return }
  localError.value = ''
  emit('submit', rememberAccount.value)
}
onMounted(() => {
  try {
    const saved = localStorage.getItem('deep-vision:remembered-account')
    if (saved) { emit('update:username', saved); rememberAccount.value = true }
  } catch { /* Login remains available when browser storage is disabled. */ }
})
</script>

<style scoped>
.login-page { --login-blue: #3377ed; min-height: 100vh; min-height: 100svh; display: flex; flex-direction: column; position: relative; overflow: hidden; color: #233651; background: linear-gradient(117deg, #edf4ff 0%, #f4f8fe 48%, #edf3fc 100%); font-family: "Inter", "PingFang SC", "Microsoft YaHei", sans-serif; isolation: isolate; }
.login-page::before { content: ""; position: absolute; inset: 0; z-index: -1; opacity: .45; background-image: radial-gradient(#bed0e8 .7px, transparent .7px); background-size: 26px 26px; mask-image: linear-gradient(to bottom, transparent 5%, #000 75%); }
.login-page::after { content: ""; position: absolute; width: 110%; height: 460px; left: -8%; bottom: -330px; border-radius: 50%; background: #fff; opacity: .65; z-index: -1; transform: rotate(-7deg); }
.ambient { position: absolute; z-index: -1; pointer-events: none; border-radius: 50%; filter: blur(55px); }
.ambient-one { width: 560px; height: 560px; top: 13%; left: 4%; background: #d8e8ff; opacity: .6; }
.ambient-two { width: 420px; height: 420px; right: -180px; bottom: 5%; background: #dce4ff; opacity: .7; }
.login-header { display: flex; align-items: center; justify-content: space-between; padding: 37px 5.2%; }
.brand { display: inline-flex; align-items: center; gap: 11px; text-decoration: none; color: #263c5d; font-size: 24px; font-weight: 750; letter-spacing: -.7px; }
.brand-mark { width: 42px; height: 42px; display: grid; place-items: center; background: linear-gradient(145deg, #438cf5, #2862d7); border-radius: 12px; color: white; box-shadow: 0 6px 14px #3479e324; }
.brand-mark svg { width: 31px; height: 31px; }
.brand-accent { color: var(--login-blue); }
.brand small { display: block; margin-top: 4px; color: #8998ad; font-size: 10px; font-weight: 400; letter-spacing: 3px; }
.header-caption { font-size: 12px; color: #8a9bb2; letter-spacing: 2px; }
.login-main { width: min(1090px, calc(100% - 96px)); margin: auto; display: grid; grid-template-columns: minmax(0, 1fr) 410px; align-items: center; gap: 100px; padding: 32px 0 54px; }
.intro { padding-left: 12px; }
.eyebrow { display: flex; align-items: center; gap: 8px; font-size: 9px; font-weight: 600; letter-spacing: 2.1px; color: #7c96bc; }
.eyebrow > span { width: 16px; height: 2px; background: #5793ed; }
.intro h1 { font-size: clamp(38px, 4vw, 54px); line-height: 1.43; letter-spacing: 2px; font-weight: 650; margin: 20px 0 17px; color: #263c5d; }
.intro h1 span { color: #3477df; }
.intro-description { font-size: 14px; color: #8293ac; line-height: 1.95; letter-spacing: 1px; margin: 0; }
.vision-art { height: 242px; position: relative; margin: 8px -22px 0 -31px; }
.scene { position: relative; width: 100%; height: 100%; z-index: 1; filter: drop-shadow(0 12px 18px #3f78c310); }
.art-orbit { position: absolute; border: 1px solid #d3e3f6; border-radius: 50%; transform: rotate(-16deg); }
.orbit-one { width: 350px; height: 130px; left: 65px; top: 72px; }
.orbit-two { width: 425px; height: 180px; left: 20px; top: 44px; opacity: .5; }
.art-label { position: absolute; display: flex; align-items: center; gap: 10px; padding: 12px 15px; border: 1px solid #ffffffea; border-radius: 10px; background: #ffffffeb; box-shadow: 0 8px 28px #35689d0c; z-index: 2; font-size: 11px; color: #526987; }
.art-label > .el-icon { font-size: 23px; color: #5b94e5; }
.art-label small { display: block; margin-top: 5px; font-size: 9px; color: #9baac0; }
.label-dataset { top: 43px; left: 11px; transform: rotate(-4deg); }
.label-model { right: -1px; bottom: 29px; transform: rotate(3deg); }
.mini-check { display: grid; place-items: center; width: 27px; height: 27px; color: #47a990; background: #eaf8f3; border-radius: 50%; font-size: 17px; }
.feature-list { display: flex; align-items: center; gap: 18px; color: #7f95b4; margin-top: 4px; font-size: 12px; }
.feature-list span { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
.feature-list .el-icon { font-size: 16px; color: #6e95c9; }
.feature-list i:not(.el-icon) { width: 1px; height: 11px; background: #cddbeb; }
.login-card { border: 1px solid #fff; border-radius: 18px; padding: 43px 36px 26px; background: #fffffff5; box-shadow: 0 18px 65px #2f5f9f0b, 0 4px 16px #2f5f9f04; }
.card-eyebrow { font-size: 10px; letter-spacing: 2.2px; font-weight: 600; color: #98a9c1; }
.card-heading h2 { font-size: 26px; font-weight: 650; margin: 12px 0 10px; color: #253a58; letter-spacing: 1px; }
.card-heading p { margin: 0; color: #9aa6b7; font-size: 12px; letter-spacing: .5px; }
.login-form { margin-top: 32px; }
.login-form :deep(.el-form-item) { margin-bottom: 22px; }
.login-form :deep(.el-form-item__label) { font-size: 12px; color: #56677f; padding: 0; margin-bottom: 9px; line-height: 18px; }
.login-form :deep(.el-input__wrapper) { height: 46px; box-sizing: border-box; border-radius: 7px; background: #f8faff; box-shadow: 0 0 0 1px #e7ecf3 inset; padding: 0 14px; transition: box-shadow .2s, background .2s; }
.login-form :deep(.el-input__wrapper:hover) { box-shadow: 0 0 0 1px #c9d8ee inset; }
.login-form :deep(.el-input__wrapper.is-focus) { background: #fff; box-shadow: 0 0 0 1px #6197ee inset, 0 0 0 3px #3377ed0b; }
.login-form :deep(.el-input__inner) { color: #435570; font-size: 13px; }
.login-form :deep(.el-input__inner::placeholder) { color: #b2bed0; }
.login-form :deep(.el-input__prefix) { margin-right: 8px; color: #9aaecb; font-size: 16px; }
.form-options { display: flex; justify-content: space-between; align-items: center; margin-top: -7px; }
.form-options > span { color: #a9b4c5; font-size: 10px; }
.form-options :deep(.el-checkbox__label) { font-size: 11px; font-weight: 400; color: #8a99b0; padding-left: 6px; }
.form-options :deep(.el-checkbox__inner) { width: 13px; height: 13px; border-radius: 3px; }
.message-space { min-height: 27px; padding-top: 3px; }
.form-error, .caps-warning { display: flex; align-items: flex-start; gap: 5px; font-size: 11px; margin: 0 0 8px; line-height: 1.5; color: #db6571; }
.form-error .el-icon { flex-shrink: 0; margin-top: 2px; }
.caps-warning { color: #ad873e; }
.login-button { display: flex; width: 100%; height: 46px; border-radius: 7px; border: 0; background: linear-gradient(100deg, #4189f4, #3071e6); box-shadow: 0 7px 16px #3479e32b; transition: transform .2s, box-shadow .2s; }
.login-button:hover { background: linear-gradient(100deg, #337de8, #2867d7); box-shadow: 0 9px 20px #3479e33b; transform: translateY(-1px); }
.login-button:active { transform: translateY(0); }
.login-button:focus-visible { outline: 3px solid #8fb8f8; outline-offset: 4px; }
.login-button :deep(.el-icon) { margin-left: 10px; }
.card-note { display: flex; justify-content: center; align-items: center; gap: 5px; color: #a7b3c5; font-size: 10px; margin-top: 27px; padding-top: 20px; border-top: 1px solid #f0f3f8; }
.card-note .el-icon { font-size: 12px; }
.checking-state { min-height: 240px; display: flex; justify-content: center; align-items: center; gap: 8px; color: #8a9bb2; font-size: 13px; }
.login-footer { display: flex; justify-content: center; gap: 12px; padding: 23px 24px 28px; font-size: 10px; color: #9eacc0; letter-spacing: .5px; }
.footer-dot { color: #b7c4d6; }
@media (min-width: 761px) and (max-height: 800px) {
  .login-header { padding-top: 23px; padding-bottom: 23px; }
  .login-main { padding-top: 12px; padding-bottom: 20px; }
  .intro h1 { font-size: 46px; margin-top: 15px; margin-bottom: 12px; }
  .vision-art { height: 200px; margin-top: 0; }
  .login-card { padding-top: 32px; padding-bottom: 22px; }
  .login-form { margin-top: 26px; }
  .login-form :deep(.el-form-item) { margin-bottom: 19px; }
  .card-note { margin-top: 22px; padding-top: 17px; }
  .login-footer { padding-top: 16px; padding-bottom: 18px; }
}
@media (min-width: 1600px) { .login-main { gap: 145px; width: 1170px; grid-template-columns: minmax(0, 1fr) 430px; } .intro h1 { font-size: 58px; } .vision-art { height: 265px; } .login-card { padding: 48px 40px 30px; } }
@media (max-width: 1080px) { .login-main { gap: 38px; width: calc(100% - 72px); grid-template-columns: minmax(0, 1fr) 370px; } .login-card { padding: 36px 28px 24px; } .intro { padding-left: 0; } .intro h1 { font-size: 41px; } .eyebrow { font-size: 8px; letter-spacing: 1px; } .vision-art { margin-left: -15px; margin-right: -10px; height: 205px; } .art-label { padding: 9px 10px; } .label-model { right: -4px; bottom: 18px; } .label-dataset { left: -10px; } .feature-list { gap: 11px; font-size: 11px; } }
@media (max-width: 760px) { .login-header { padding: 27px 25px; } .brand { font-size: 22px; } .header-caption { display: none; } .login-main { display: block; width: min(410px, calc(100% - 40px)); padding: 24px 0 32px; } .intro { display: none; } .login-card { padding: 36px 30px 25px; } .login-footer { flex-wrap: wrap; row-gap: 5px; font-size: 9px; padding: 20px 16px; } .ambient-one { left: -160px; top: 10%; } }
@media (max-width: 380px) { .login-header { padding: 22px; } .login-card { padding: 30px 23px 23px; } .form-options > span { display: none; } .login-footer { flex-direction: column; align-items: center; } .footer-dot { display: none; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition: none !important; animation: none !important; } }
</style>
