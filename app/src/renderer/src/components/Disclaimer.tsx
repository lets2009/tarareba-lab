export default function Disclaimer({ text }: { text: string }) {
  return (
    <footer className="footer">
      <p>{text}</p>
      <p>
        タラレバラボ（MIT ライセンスのフリーソフト）・提供:{' '}
        <a href="#" onClick={(e) => { e.preventDefault(); window.moshimo.openExternal('https://mileage-techno.com/ai-shain/') }}>
          マイレージテクノ「AI社員」
        </a>
      </p>
      <p>
        銘柄名の候補: 出典{' '}
        <a href="#" onClick={(e) => { e.preventDefault(); window.moshimo.openExternal('https://disclosure2.edinet-fsa.go.jp/') }}>EDINET（金融庁）</a>
        の提出者一覧（
        <a href="#" onClick={(e) => { e.preventDefault(); window.moshimo.openExternal('https://www.digital.go.jp/resources/open_data/public_data_license_v1.0') }}>公共データ利用規約 第1.0版</a>
        ）をもとに、タラレバラボが加工して作成。米国株は米国証券取引委員会（SEC）の公開一覧をもとに作成
      </p>
    </footer>
  )
}
