import { useState } from 'react'
import { Alert, Button, Card, CardContent, Stack, Typography } from '@mui/material'
import { api } from '../services/api'

export default function ReportsPage() {
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const get = async (period) => {
    setBusy(period); setError('')
    try { await api.downloadReport(period) } catch (e) { setError(e.message) } finally { setBusy('') }
  }
  return (
    <Card><CardContent>
      <Typography variant="h5" gutterBottom>AI-Powered Reports</Typography>
      <Typography color="text.secondary" sx={{ mb: 2 }}>
        PDF with emission trends, risk-score trend, fraud summary, credit activity and AI recommendations, built from your stored data.
      </Typography>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <Stack direction="row" spacing={2}>
        <Button variant="contained" disabled={!!busy} onClick={() => get('monthly')}>{busy === 'monthly' ? 'Generating…' : 'Monthly report'}</Button>
        <Button variant="outlined" disabled={!!busy} onClick={() => get('yearly')}>{busy === 'yearly' ? 'Generating…' : 'Yearly report'}</Button>
      </Stack>
    </CardContent></Card>
  )
}
