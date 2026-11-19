import { useEffect, useRef, useState } from 'react'
import { Box, Button, Card, CardContent, Paper, Stack, TextField, Typography } from '@mui/material'
import { api } from '../services/api'

const SUGGESTIONS = ['What is my risk score?', 'What is my credit balance?', 'How can I improve?', 'Any fraud alerts?']

export default function ChatbotPage() {
  const [messages, setMessages] = useState([{ from: 'bot', text: 'Hi! Ask me about your emissions, risk score, credits, penalties or certificates.' }])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  const send = async (text) => {
    const q = (text ?? input).trim()
    if (!q) return
    setInput(''); setBusy(true)
    setMessages((m) => [...m, { from: 'user', text: q }])
    try {
      const r = await api.askChatbot(q)
      setMessages((m) => [...m, { from: 'bot', text: r.reply }])
    } catch (e) {
      setMessages((m) => [...m, { from: 'bot', text: `Error: ${e.message}` }])
    } finally { setBusy(false) }
  }

  return (
    <Card><CardContent>
      <Typography variant="h5" gutterBottom>Carbon Assistant</Typography>
      <Box sx={{ height: 380, overflowY: 'auto', mb: 2 }}>
        {messages.map((m, i) => (
          <Box key={i} sx={{ display: 'flex', justifyContent: m.from === 'user' ? 'flex-end' : 'flex-start', mb: 1 }}>
            <Paper sx={{ p: 1.2, maxWidth: '80%', bgcolor: m.from === 'user' ? 'primary.main' : 'grey.100', color: m.from === 'user' ? '#fff' : 'inherit' }}>{m.text}</Paper>
          </Box>
        ))}
        <div ref={end} />
      </Box>
      <Stack direction="row" spacing={1} sx={{ mb: 1, flexWrap: 'wrap' }}>
        {SUGGESTIONS.map((s) => <Button key={s} size="small" variant="outlined" onClick={() => send(s)}>{s}</Button>)}
      </Stack>
      <Stack direction="row" spacing={1}>
        <TextField fullWidth size="small" placeholder="Type your question…" value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} />
        <Button variant="contained" disabled={busy} onClick={() => send()}>Send</Button>
      </Stack>
    </CardContent></Card>
  )
}
