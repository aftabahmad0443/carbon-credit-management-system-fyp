import { useCallback, useEffect, useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip, Divider, Grid, Stack, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { api, ApiError } from '../services/api'

export default function CreditsPage() {
  const [data, setData] = useState(null)
  const [market, setMarket] = useState([])
  const [msg, setMsg] = useState(null)
  const [wallet, setWallet] = useState('')
  const [listing, setListing] = useState({ amount: '', price: '' })

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([api.creditsSummary(), api.market()])
      setData(s)
      setMarket(m)
      setWallet(s.wallet || '')
    } catch (e) {
      setMsg({ type: 'error', text: e instanceof ApiError ? e.message : 'Failed to load' })
    }
  }, [])
  useEffect(() => { load() }, [load])

  const act = async (fn, okText) => {
    try {
      const res = await fn()
      const customText = typeof okText === 'function' ? okText(res) : okText
      setMsg({ type: 'success', text: customText })
      await load()
    } catch (e) {
      setMsg({ type: 'error', text: e instanceof ApiError ? e.message : 'Action failed' })
    }
  }

  const connectMetaMask = async () => {
    if (!window.ethereum) return setMsg({ type: 'error', text: 'MetaMask not found in this browser.' })
    const [addr] = await window.ethereum.request({ method: 'eth_requestAccounts' })
    setWallet(addr)
    act(() => api.linkWallet(addr), 'Wallet linked')
  }

  if (!data) return <Typography>Loading…</Typography>
  const graceActive = data.grace_periods.find((g) => g.status === 'active')

  return (
    <Stack spacing={3}>
      {msg && <Alert severity={msg.type} onClose={() => setMsg(null)}>{msg.text}</Alert>}
      <Grid container spacing={2}>
        <Grid item xs={12} md={4}>
          <Card><CardContent>
            <Typography color="text.secondary">Carbon credit balance</Typography>
            <Typography variant="h3" color="primary">{data.balance.toFixed(2)}</Typography>
            <Typography variant="caption">
              CCR (ERC-20){data.on_chain_balance != null ? ` • On-chain: ${data.on_chain_balance.toFixed(2)}` : ''}
            </Typography>
          </CardContent></Card>
        </Grid>
        <Grid item xs={12} md={8}>
          <Card><CardContent>
            <Typography variant="h6" gutterBottom>
              Blockchain wallet ({data.blockchain?.network || 'Ethereum testnet'})
            </Typography>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
              <TextField size="small" fullWidth label="Wallet address (0x…)" value={wallet} onChange={(e) => setWallet(e.target.value)} />
              <Button variant="contained" onClick={() => act(() => api.linkWallet(wallet), 'Wallet linked')}>Link</Button>
              <Button variant="outlined" onClick={connectMetaMask}>MetaMask</Button>
            </Stack>
          </CardContent></Card>
        </Grid>
      </Grid>

      {graceActive && (
        <Alert severity="warning" action={
          <Stack direction="row" spacing={1}>
            <Button size="small" onClick={() => act(() => api.resolveGrace(true), 'Grace resolved: penalty cancelled')}>Score improved</Button>
            <Button size="small" onClick={() => act(() => api.resolveGrace(false), 'Grace checked')}>Enforce</Button>
          </Stack>
        }>
          Penalty grace period active until {String(graceActive.deadline).slice(0, 10)} ({graceActive.penalty} credits at risk).
        </Alert>
      )}

      <Card><CardContent>
        <Typography variant="h6" gutterBottom>Improvement challenges (+15 CCR reward each)</Typography>
        {data.challenges.length === 0 && <Typography color="text.secondary">No challenges yet (issued for the Alert band).</Typography>}
        {data.challenges.map((c) => (
          <Stack key={c.id} direction="row" justifyContent="space-between" alignItems="center" sx={{ py: 0.75 }}>
            <Box><strong>{c.title}</strong> — {c.description}</Box>
            {c.status === 'done'
              ? <Chip label="Done (+15 CCR)" color="success" size="small" />
              : (
                <Button
                  size="small"
                  variant="outlined"
                  onClick={() =>
                    act(
                      () => api.completeChallenge(c.id),
                      (r) => `Challenge completed! +${r?.reward_credits ?? 15} CCR awarded (${r?.note || 'recorded'}).`
                    )
                  }
                >
                  Mark done (+15 CCR)
                </Button>
              )}
          </Stack>
        ))}
      </CardContent></Card>

      <Card><CardContent>
        <Typography variant="h6" gutterBottom>Excellence certificates (NFT)</Typography>
        {data.certificates.length === 0 ? <Typography color="text.secondary">None yet — reach the Excellent band (score 0–30).</Typography>
          : data.certificates.map((c) => (
            <Chip key={c.id} sx={{ mr: 1, mb: 1 }} color="success" label={`${String(c.created_at).slice(0, 10)} ${c.tx_hash ? '• ' + c.tx_hash.slice(0, 10) + '…' : '• pending on-chain'}`} />
          ))}
      </CardContent></Card>

      <Card><CardContent>
        <Typography variant="h6" gutterBottom>Marketplace</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mb: 2 }}>
          <TextField size="small" type="number" label="Credits to sell" value={listing.amount} onChange={(e) => setListing({ ...listing, amount: e.target.value })} />
          <TextField size="small" type="number" label="Price per credit" value={listing.price} onChange={(e) => setListing({ ...listing, price: e.target.value })} />
          <Button variant="contained" onClick={() => act(() => api.createListing(Number(listing.amount), Number(listing.price)), 'Listing created')}>List</Button>
        </Stack>
        <Table size="small">
          <TableHead><TableRow><TableCell>Amount</TableCell><TableCell>Price</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {market.map((l) => (
              <TableRow key={l.id}>
                <TableCell>{l.amount}</TableCell><TableCell>{l.price_per_credit}</TableCell>
                <TableCell><Button size="small" onClick={() => act(() => api.buyListing(l.id), 'Purchase complete')}>Buy</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent></Card>

      <Card><CardContent>
        <Typography variant="h6" gutterBottom>Transaction history</Typography>
        <Divider sx={{ mb: 1 }} />
        <Table size="small">
          <TableHead><TableRow><TableCell>Date</TableCell><TableCell>Type</TableCell><TableCell>Amount</TableCell><TableCell>Details</TableCell></TableRow></TableHead>
          <TableBody>
            {data.transactions.map((t) => (
              <TableRow key={t.id}>
                <TableCell>{String(t.created_at).slice(0, 10)}</TableCell><TableCell>{t.tx_type}</TableCell>
                <TableCell>{t.amount}</TableCell><TableCell>{t.note}{t.tx_hash ? ` (${t.tx_hash.slice(0, 12)}…)` : ''}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent></Card>
    </Stack>
  )
}