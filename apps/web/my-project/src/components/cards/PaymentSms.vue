<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { client, demo } from '../../api/client'
import type { Draft, SmsChallenge, SmsProof } from '../../api/types'

const props = defineProps<{ draft: Draft; busy: boolean }>()
const emit = defineEmits<{ confirm: [SmsProof] }>()
const challenge = ref<SmsChallenge>()
const code = ref('')
const error = ref('')
const sending = ref(false)
const canResend = ref(true)
const expired = ref(false)
let resendTimer: ReturnType<typeof setTimeout>
let expiryTimer: ReturnType<typeof setTimeout>

onBeforeUnmount(() => {
  clearTimeout(resendTimer)
  clearTimeout(expiryTimer)
})

async function requestSms() {
  error.value = ''
  sending.value = true
  try {
    const result = await (await client()).requestSms(props.draft.draftId, props.draft.version)
    challenge.value = result
    code.value = ''
    clearTimeout(resendTimer)
    clearTimeout(expiryTimer)
    canResend.value = false
    expired.value = false
    resendTimer = setTimeout(() => { canResend.value = true }, Math.max(0, Date.parse(result.resendAt) - Date.now()))
    expiryTimer = setTimeout(() => { expired.value = true }, Math.max(0, Date.parse(result.expiresAt) - Date.now()))
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : 'Не удалось отправить SMS.'
  } finally {
    sending.value = false
  }
}

function confirm() {
  if (!challenge.value || expired.value || !/^[0-9]{6}$/.test(code.value)) return
  emit('confirm', { challengeId: challenge.value.challengeId, code: code.value })
  code.value = ''
}
</script>

<template>
  <div class="sms">
    <button
      v-if="!challenge"
      type="button"
      class="primary"
      :disabled="busy || sending"
      @click="requestSms"
    >Подтвердить по SMS</button>
    <form v-else @submit.prevent="confirm">
      <label>
        Код на номер {{ challenge.maskedPhone }}
        <input v-model="code" type="text" inputmode="numeric" autocomplete="one-time-code"
               maxlength="6" pattern="[0-9]{6}" required :disabled="busy || sending || expired" />
      </label>
      <small v-if="demo">Код в браузерном демо — 123456.</small>
      <small v-else-if="challenge.demo">Тестовое SMS доступно в терминале сервера через sms-inbox.</small>
      <small v-if="expired" role="status">Код истёк. Запросите новый.</small>
      <div class="sms-actions">
        <button type="submit" class="primary" :disabled="busy || sending || expired || !/^[0-9]{6}$/.test(code)">
          Подтвердить платёж
        </button>
        <button type="button" :disabled="busy || sending || !canResend" @click="requestSms">Отправить снова</button>
      </div>
    </form>
    <small v-if="error" role="alert">{{ error }}</small>
  </div>
</template>

<style scoped>
.sms form, .sms label { display: grid; gap: .5rem; }
.sms input {
  width: 9rem;
  padding: .5rem .65rem;
  border: 1px solid color-mix(in srgb, var(--accent) 72%, var(--line));
  border-radius: .65rem;
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  letter-spacing: .2em;
}
.sms input:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}
.sms-actions { display: flex; flex-wrap: wrap; gap: .5rem; }
.sms button { border: 1px solid currentColor; border-radius: .75rem; padding: .5rem .85rem; }
.sms button:disabled { opacity: .55; }
</style>
