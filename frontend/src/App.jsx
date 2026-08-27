import { useCallback, useEffect, useState } from "react";

import Header from "./components/Header";
import MediaUploader from "./components/MediaUploader";
import MediaGrid from "./components/MediaGrid";
import MusicUploader from "./components/MusicUploader";
import StyleSelector from "./components/StyleSelector";
import GenerateButton from "./components/GenerateButton";

const MEDIA_ACCEPTED_EXTENSIONS = [
  ".jpg",
  ".jpeg",
  ".png",
  ".heic",
  ".heif",
  ".mp4",
  ".mov",
  ".webm",
];

const MUSIC_ACCEPTED_EXTENSIONS = [
  ".mp3",
  ".wav",
  ".m4a",
  ".flac",
];

function App() {
  const [mediaFiles, setMediaFiles] = useState([]);
  const [musicFile, setMusicFile] = useState(null);
  const [selectedStyle, setSelectedStyle] = useState("cinematic");

  const [isGenerating, setIsGenerating] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [statusMessage, setStatusMessage] = useState("");

  const addMediaFiles = useCallback((incomingFiles) => {
    setErrorMessage("");
    setStatusMessage("");

    const files = Array.from(incomingFiles || []);

    const validFiles = files.filter((file) => {
      const extension = getExtension(file.name);

      return MEDIA_ACCEPTED_EXTENSIONS.includes(extension);
    });

    if (validFiles.length !== files.length) {
      setErrorMessage(
        "Some files were skipped because their format is not supported."
      );
    }

    setMediaFiles((currentFiles) => {
      const existingKeys = new Set(
        currentFiles.map((file) => createFileKey(file))
      );

      const newFiles = validFiles.filter(
        (file) => !existingKeys.has(createFileKey(file))
      );

      return [...currentFiles, ...newFiles];
    });
  }, []);

  const removeMediaFile = useCallback((fileToRemove) => {
    setMediaFiles((currentFiles) =>
      currentFiles.filter(
        (file) => createFileKey(file) !== createFileKey(fileToRemove)
      )
    );

    setErrorMessage("");
    setStatusMessage("");
  }, []);

  const clearMediaFiles = useCallback(() => {
    setMediaFiles([]);
    setErrorMessage("");
    setStatusMessage("");
  }, []);

  const handleMusicChange = useCallback((file) => {
    setMusicFile(file);
    setErrorMessage("");
    setStatusMessage("");
  }, []);

  const removeMusic = useCallback(() => {
    setMusicFile(null);
    setErrorMessage("");
    setStatusMessage("");
  }, []);

  const handleGenerate = useCallback(() => {
    setErrorMessage("");
    setStatusMessage("");

    if (mediaFiles.length === 0) {
      setErrorMessage(
        "Please add at least one photo or video before generating."
      );
      return;
    }

    if (!musicFile) {
      setErrorMessage(
        "Please select one music file before generating your reel."
      );
      return;
    }

    setIsGenerating(true);

    // Backend integration comes in Phase 2.
    setStatusMessage(
      "Your reel configuration is ready. Backend generation will be connected next."
    );

    window.setTimeout(() => {
      setIsGenerating(false);
    }, 1200);
  }, [mediaFiles, musicFile]);

  useEffect(() => {
    return () => {
      // Individual components own their preview object URLs.
    };
  }, []);

  const totalSize = mediaFiles.reduce(
    (total, file) => total + file.size,
    0
  );

  return (
    <div className="app-shell">
      <div className="ambient ambient-one" />
      <div className="ambient ambient-two" />

      <main className="app-container">
        <Header />

        <section className="hero-section">
          <div className="hero-badge">
            <span className="hero-badge-dot" />
            AI-powered cinematic editing
          </div>

          <h1>
            Turn your memories into
            <span> cinematic reels.</span>
          </h1>

          <p>
            Add your photos, videos and music. Our AI will find the best
            moments, understand the music and build your reel automatically.
          </p>
        </section>

        <section className="workspace">
          <div className="workspace-main">
            <MediaUploader
              onFilesSelected={addMediaFiles}
              acceptedExtensions={MEDIA_ACCEPTED_EXTENSIONS}
            />

            <MediaGrid
              files={mediaFiles}
              onRemove={removeMediaFile}
              onClear={clearMediaFiles}
            />

            {mediaFiles.length > 0 && (
              <div className="media-summary">
                <div>
                  <strong>{mediaFiles.length}</strong>
                  <span>
                    {mediaFiles.length === 1 ? " media file" : " media files"}
                  </span>
                </div>

                <div>
                  <strong>{formatFileSize(totalSize)}</strong>
                  <span> selected</span>
                </div>
              </div>
            )}
          </div>

          <aside className="workspace-sidebar">
            <MusicUploader
              musicFile={musicFile}
              onMusicSelected={handleMusicChange}
              onRemove={removeMusic}
              acceptedExtensions={MUSIC_ACCEPTED_EXTENSIONS}
            />

            <StyleSelector
              selectedStyle={selectedStyle}
              onChange={setSelectedStyle}
            />

            <div className="generation-card">
              <div className="generation-card-header">
                <div>
                  <span className="section-eyebrow">READY TO CREATE</span>
                  <h2>Your reel</h2>
                </div>

                <div className="generation-icon">✦</div>
              </div>

              <div className="generation-summary">
                <SummaryRow
                  label="Media"
                  value={`${mediaFiles.length} files`}
                />

                <SummaryRow
                  label="Music"
                  value={musicFile ? musicFile.name : "Not selected"}
                />

                <SummaryRow
                  label="Style"
                  value={formatStyleName(selectedStyle)}
                />
              </div>

              {errorMessage && (
                <div className="message message-error">
                  <span>!</span>
                  {errorMessage}
                </div>
              )}

              {statusMessage && (
                <div className="message message-success">
                  <span>✓</span>
                  {statusMessage}
                </div>
              )}

              <GenerateButton
                disabled={
                  mediaFiles.length === 0 ||
                  !musicFile ||
                  isGenerating
                }
                isGenerating={isGenerating}
                onClick={handleGenerate}
              />

              <p className="generation-note">
                Your original files stay untouched. The AI pipeline will
                analyze and create a separate reel.
              </p>
            </div>
          </aside>
        </section>
      </main>
    </div>
  );
}

function SummaryRow({ label, value }) {
  return (
    <div className="summary-row">
      <span>{label}</span>
      <strong title={value}>{value}</strong>
    </div>
  );
}

function getExtension(filename) {
  const dotIndex = filename.lastIndexOf(".");

  if (dotIndex === -1) {
    return "";
  }

  return filename.substring(dotIndex).toLowerCase();
}

function createFileKey(file) {
  return `${file.name}-${file.size}-${file.lastModified}`;
}

function formatFileSize(bytes) {
  if (!bytes) {
    return "0 B";
  }

  const units = ["B", "KB", "MB", "GB"];
  const index = Math.floor(Math.log(bytes) / Math.log(1024));

  return `${(bytes / Math.pow(1024, index)).toFixed(
    index === 0 ? 0 : 1
  )} ${units[index]}`;
}

function formatStyleName(style) {
  return style
    .split("-")
    .map(
      (word) => word.charAt(0).toUpperCase() + word.slice(1)
    )
    .join(" ");
}

export default App;