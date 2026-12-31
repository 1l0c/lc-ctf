<script setup lang="ts">
import { ref, onMounted } from 'vue'

interface Comment {
  id: number
  author: string
  body: string
  created: string
}

const comments = ref<Comment[]>([])
const author = ref('')
const body = ref('')
const posting = ref(false)
const reportState = ref('')
const loaded = ref(false)

async function loadComments() {
  const res = await fetch('/api/comments')
  comments.value = await res.json()
  loaded.value = true
}

async function addComment() {
  if (!body.value.trim()) return
  posting.value = true
  try {
    await fetch('/api/comments', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ author: author.value || 'guest', body: body.value }),
    })
    body.value = ''
    await loadComments()
  } finally {
    posting.value = false
  }
}

async function reportThread() {
  reportState.value = 'Asking a moderator to take a look...'
  const res = await fetch('/api/report', { method: 'POST' })
  const data = await res.json()
  if (data.id === undefined) {
    reportState.value = 'Could not reach a moderator right now.'
    return
  }
  const started = Date.now()
  const poll = async () => {
    const s = await (await fetch('/api/bot-status?id=' + data.id)).json()
    if (s && (s.state === 'done' || s.state === 'failed')) {
      reportState.value = 'Moderator ' + (s.state === 'done' ? 'visited the thread.' : 'could not open the thread.')
      await loadComments()
      return
    }
    if (Date.now() - started < 40000) {
      setTimeout(poll, 1500)
    } else {
      reportState.value = 'Still waiting for a moderator...'
    }
  }
  setTimeout(poll, 1500)
}

onMounted(loadComments)
</script>

<template>
  <main class="page">
    <h1>Team discussion</h1>
    <p class="intro">
      Share a note with the team. If something here needs attention, use
      <em>Report to a moderator</em> and one will come and read the thread.
    </p>

    <section class="thread">
      <article v-for="c in comments" :key="c.id" class="comment" :data-initial="c.author[0]">
        <header>
          <span class="who">{{ c.author }}</span>
          <span class="when">{{ c.created }}</span>
        </header>
        <!-- Render the comment so basic formatting (bold, links) shows through. -->
        <div class="body" v-html="c.body"></div>
      </article>
      <p v-if="loaded && comments.length === 0" class="empty">No comments yet.</p>
    </section>

    <form class="composer" @submit.prevent="addComment">
      <input v-model="author" class="name" type="text" placeholder="Your name" maxlength="40" />
      <textarea v-model="body" class="text" placeholder="Write a comment" rows="3" maxlength="2000"></textarea>
      <div class="actions">
        <button type="submit" :disabled="posting">Post comment</button>
        <button type="button" class="report" @click="reportThread">Report to a moderator</button>
      </div>
      <p v-if="reportState" class="status">{{ reportState }}</p>
    </form>
  </main>
  <header class="topbar"><span class="brand">Comments</span></header>
</template>

<style>
:root {
  color-scheme: light;
  font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
}
body {
  margin: 0;
  background: #f4f5f7;
  color: #1f2430;
}
.page {
  max-width: 680px;
  margin: 0 auto;
  padding: 24px 16px 64px;
}
h1 {
  font-size: 1.5rem;
}
.intro {
  color: #4a5160;
}
.thread {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 20px 0;
}
.comment {
  background: #fff;
  border: 1px solid #e2e5ea;
  border-radius: 8px;
  padding: 12px 14px;
}
.comment header {
  display: flex;
  justify-content: space-between;
  font-size: 0.8rem;
  color: #7a8294;
  margin-bottom: 6px;
}
.who {
  font-weight: 600;
  color: #2b3240;
}
.body {
  white-space: pre-wrap;
  word-wrap: break-word;
}
.empty {
  color: #7a8294;
}
.composer {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: #fff;
  border: 1px solid #e2e5ea;
  border-radius: 8px;
  padding: 14px;
}
.name,
.text {
  font: inherit;
  padding: 8px 10px;
  border: 1px solid #ccd1da;
  border-radius: 6px;
}
.actions {
  display: flex;
  gap: 8px;
}
button {
  font: inherit;
  padding: 8px 14px;
  border: 0;
  border-radius: 6px;
  background: #3b5bdb;
  color: #fff;
  cursor: pointer;
}
button.report {
  background: #495057;
}
button:disabled {
  opacity: 0.6;
  cursor: default;
}
.status {
  margin: 4px 0 0;
  color: #495057;
  font-size: 0.9rem;
}
</style>
<style src="./_theme.css"></style>
