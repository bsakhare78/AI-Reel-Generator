import { useRef } from "react";

function MusicUploader({
  musicFile,
  onMusicSelected,
  onRemove,
  acceptedExtensions,
}) {
  const inputRef = useRef(null);

  const handleChange = (event) => {
    const file = event.target.files?.[0];

    if (file) {
      onMusicSelected(file);
    }

    event.target.value = "";
  };

  return (
    <section className="panel music-panel">
      <div className="panel-heading">
        <div>
          <span className="section-eyebrow">
            STEP 02
          </span>

          <h2>Choose music</h2>
        </div>
      </div>

      <input
        ref={inputRef}
        type="file"
        hidden
        accept={acceptedExtensions.join(",")}
        onChange={handleChange}
      />

      {!musicFile ? (
        <button
          type="button"
          className="music-drop"
          onClick={() => inputRef.current?.click()}
        >
          <div className="music-icon">♫</div>

          <div>
            <strong>Add your soundtrack</strong>

            <span>
              MP3, WAV, M4A or FLAC
            </span>
          </div>

          <span className="music-arrow">→</span>
        </button>
      ) : (
        <div className="selected-music">
          <div className="music-icon">♫</div>

          <div className="selected-music-info">
            <strong title={musicFile.name}>
              {musicFile.name}
            </strong>

            <span>
              {formatFileSize(musicFile.size)}
            </span>
          </div>

          <button
            type="button"
            className="music-remove"
            onClick={onRemove}
            aria-label="Remove music"
          >
            ×
          </button>
        </div>
      )}
    </section>
  );
}

function formatFileSize(bytes) {
  if (!bytes) {
    return "0 B";
  }

  const units = ["B", "KB", "MB", "GB"];
  const index = Math.floor(
    Math.log(bytes) / Math.log(1024)
  );

  return `${(
    bytes / Math.pow(1024, index)
  ).toFixed(index === 0 ? 0 : 1)} ${units[index]}`;
}

export default MusicUploader;