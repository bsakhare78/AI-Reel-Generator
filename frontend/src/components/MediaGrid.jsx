import { useEffect, useMemo } from "react";

function MediaGrid({
  files,
  onRemove,
  onClear,
}) {
  const previewUrls = useMemo(() => {
    const map = new Map();

    files.forEach((file) => {
      const extension = getExtension(file.name);

      if (
        extension === ".heic" ||
        extension === ".heif"
      ) {
        return;
      }

      map.set(
        createFileKey(file),
        URL.createObjectURL(file)
      );
    });

    return map;
  }, [files]);

  useEffect(() => {
    return () => {
      previewUrls.forEach((url) => {
        URL.revokeObjectURL(url);
      });
    };
  }, [previewUrls]);

  if (files.length === 0) {
    return (
      <div className="empty-media-state">
        <div className="empty-media-icon">＋</div>
        <div>
          <strong>No media selected yet</strong>
          <p>
            Add photos and videos above to start building
            your reel.
          </p>
        </div>
      </div>
    );
  }

  return (
    <section className="media-section">
      <div className="media-section-header">
        <div>
          <span className="section-eyebrow">
            YOUR MEDIA
          </span>

          <h2>
            {files.length}{" "}
            {files.length === 1 ? "file" : "files"}
          </h2>
        </div>

        <button
          type="button"
          className="text-button"
          onClick={onClear}
        >
          Clear all
        </button>
      </div>

      <div className="media-grid">
        {files.map((file) => {
          const extension = getExtension(file.name);

          const isVideo = [
            ".mp4",
            ".mov",
            ".webm",
          ].includes(extension);

          const isHeic =
            extension === ".heic" ||
            extension === ".heif";

          const previewUrl = previewUrls.get(
            createFileKey(file)
          );

          return (
            <article
              className="media-card"
              key={createFileKey(file)}
            >
              <div className="media-preview">
                {isHeic ? (
                  <div className="heic-preview">
                    <span>HEIC</span>
                    <small>Image</small>
                  </div>
                ) : isVideo ? (
                  <video
                    src={previewUrl}
                    muted
                    playsInline
                    preload="metadata"
                  />
                ) : (
                  <img
                    src={previewUrl}
                    alt={file.name}
                  />
                )}

                <div className="media-type-badge">
                  {isVideo ? "VIDEO" : "IMAGE"}
                </div>

                <button
                  type="button"
                  className="remove-media-button"
                  onClick={(event) => {
                    event.stopPropagation();
                    onRemove(file);
                  }}
                  aria-label={`Remove ${file.name}`}
                >
                  ×
                </button>
              </div>

              <div className="media-card-info">
                <strong title={file.name}>
                  {file.name}
                </strong>

                <span>
                  {formatFileSize(file.size)}
                </span>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function getExtension(filename) {
  const index = filename.lastIndexOf(".");

  return index === -1
    ? ""
    : filename.substring(index).toLowerCase();
}

function createFileKey(file) {
  return `${file.name}-${file.size}-${file.lastModified}`;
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

export default MediaGrid;