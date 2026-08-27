function Header() {
  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">✦</div>

        <div>
          <div className="brand-name">AI Reel Generator</div>
          <div className="brand-caption">Cinematic AI editing</div>
        </div>
      </div>

      <div className="topbar-status">
        <span className="status-dot" />
        AI Engine Ready
      </div>
    </header>
  );
}

export default Header;