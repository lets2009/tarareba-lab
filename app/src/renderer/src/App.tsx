import { useEffect, useState } from 'react'

export default function App() {
  const [status, setStatus] = useState('起動中…')
  useEffect(() => {
    window.moshimo.api('/health').then((j) => setStatus(`エンジン ${j.version}`), (e) => setStatus(String(e.message)))
  }, [])
  return <div id="status">{status}</div>
}
