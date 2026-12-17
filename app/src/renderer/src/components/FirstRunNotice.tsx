const KEY = 'moshimo.firstRunAccepted'

export const firstRunAccepted = () => localStorage.getItem(KEY) === '1'

export default function FirstRunNotice({ disclaimer, onAccept }: { disclaimer: string; onAccept: () => void }) {
  return (
    <div className="modal-backdrop">
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="fr-title">
        <h2 id="fr-title">はじめにお読みください</h2>
        <p>{disclaimer}</p>
        <p>価格データは Yahoo Finance からこのパソコンで取得し、パソコン内に保存します。入力した内容や結果を外部に送信することはありません。</p>
        <button className="primary" onClick={() => { localStorage.setItem(KEY, '1'); onAccept() }}>
          同意して始める
        </button>
      </div>
    </div>
  )
}
