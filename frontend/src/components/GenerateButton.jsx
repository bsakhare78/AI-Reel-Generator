function GenerateButton({
  disabled,
  isGenerating,
  onClick,
}) {
  return (
    <button
      type="button"
      className="generate-button"
      disabled={disabled}
      onClick={onClick}
    >
      {isGenerating ? (
        <>
          <span className="spinner" />
          Preparing your reel...
        </>
      ) : (
        <>
          <span>✦</span>
          Generate Reel
          <span className="generate-arrow">
            →
          </span>
        </>
      )}
    </button>
  );
}

export default GenerateButton;