export default function Disclaimer({ text }: { text: string }) {
  return (
    <footer className="footer">
      <p>{text}</p>
      <p>
        もしもバックテスト（MIT ライセンスのフリーソフト）・提供:{' '}
        <a href="#" onClick={(e) => { e.preventDefault(); window.moshimo.openExternal('https://mileage-techno.com/ai-shain/') }}>
          マイレージテクノ「AI社員」
        </a>
      </p>
    </footer>
  )
}
