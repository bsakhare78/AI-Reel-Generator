const styles = [
  {
    id: "cinematic",
    name: "Cinematic",
    icon: "◈",
  },
  {
    id: "birthday",
    name: "Birthday",
    icon: "✦",
  },
  {
    id: "travel",
    name: "Travel",
    icon: "⌁",
  },
  {
    id: "romantic",
    name: "Romantic",
    icon: "♡",
  },
  {
    id: "motivational",
    name: "Motivational",
    icon: "↗",
  },
  {
    id: "energetic",
    name: "Energetic",
    icon: "⚡",
  },
  {
    id: "emotional",
    name: "Emotional",
    icon: "◌",
  },
  {
    id: "celebration",
    name: "Celebration",
    icon: "✧",
  },
];

function StyleSelector({
  selectedStyle,
  onChange,
}) {
  return (
    <section className="panel style-panel">
      <div className="panel-heading">
        <div>
          <span className="section-eyebrow">
            STEP 03
          </span>

          <h2>Choose your mood</h2>
        </div>
      </div>

      <div className="style-grid">
        {styles.map((style) => {
          const selected =
            selectedStyle === style.id;

          return (
            <button
              type="button"
              key={style.id}
              className={`style-option ${
                selected ? "style-option-selected" : ""
              }`}
              onClick={() => onChange(style.id)}
            >
              <span className="style-option-icon">
                {style.icon}
              </span>

              <span>
                {style.name}
              </span>

              {selected && (
                <span className="style-check">
                  ✓
                </span>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default StyleSelector;