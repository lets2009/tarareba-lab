import { useEffect, useState } from 'react'
import BacktestPage from './pages/BacktestPage'
import ActualPage from './pages/ActualPage'
import Disclaimer from './components/Disclaimer'
import FirstRunNotice, { firstRunAccepted } from './components/FirstRunNotice'
import type { Meta } from './lib/types'

const TABS = [
  { key: 'strategy', title: '戦略を試す', desc: '売買ルールを過去の価格で計算' },
  { key: 'actual', title: '実際の売買と比べる', desc: '楽天の取引履歴を指数と比べる' }
] as const

export default function App() {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [accepted, setAccepted] = useState(firstRunAccepted())
  const [engineMsg, setEngineMsg] = useState<string | null>(null)
  const [tab, setTab] = useState<'strategy' | 'actual'>('strategy')
  const [actualOpened, setActualOpened] = useState(false)

  useEffect(() => {
    window.moshimo.onEngineEvent((e) =>
      setEngineMsg(e === 'restarted' ? '計算エンジンが停止しました。再起動しましたので、もう一度お試しください。' : '計算エンジンを再起動できませんでした。アプリを終了して起動し直してください。')
    )
    window.moshimo.api('/meta').then(setMeta, (e) => setLoadError(String(e?.message ?? e)))
  }, [])

  return (
    <div className="app">
      <header className="header">
        <h1>タラレバラボ <small className="logo-en">TaraReba Lab</small></h1>
        <span className="muted">株・指数・FX・投資信託の「もしも」を過去の価格で検証</span>
      </header>
      {meta && (
        <nav className="tabbar" role="tablist" aria-label="画面の切り替え">
          {TABS.map((t) => (
            <button
              key={t.key}
              id={`tab-${t.key}`}
              role="tab"
              aria-selected={tab === t.key}
              aria-controls={`panel-${t.key}`}
              className="tabbar-tab"
              onClick={() => {
                setTab(t.key)
                if (t.key === 'actual') setActualOpened(true)
              }}
            >
              <span className="tabbar-title">{t.title}</span>
              {/* 説明は見た目だけ（タブの読み上げ名は題名だけにする） */}
              <span className="tabbar-desc" aria-hidden="true">{t.desc}</span>
            </button>
          ))}
        </nav>
      )}
      {engineMsg && <div className="banner" role="status">{engineMsg}</div>}
      {loadError && <p className="error" role="alert">{loadError}</p>}
      {/* タブを切り替えても入力や結果が消えないよう、隠すだけにする */}
      {meta ? (
        <>
          <div className="tab-page" role="tabpanel" id="panel-strategy" aria-labelledby="tab-strategy" hidden={tab !== 'strategy'}><BacktestPage meta={meta} /></div>
          {actualOpened && <div className="tab-page" role="tabpanel" id="panel-actual" aria-labelledby="tab-actual" hidden={tab !== 'actual'}><ActualPage /></div>}
        </>
      ) : (
        !loadError && <p className="loading">起動中…</p>
      )}
      {meta && !accepted && <FirstRunNotice disclaimer={meta.disclaimer} onAccept={() => setAccepted(true)} />}
      <Disclaimer text={meta?.disclaimer ?? '本ソフトは過去データによる検証ツールであり、投資助言ではありません。検証結果は将来の成果を保証しません。'} />
    </div>
  )
}
