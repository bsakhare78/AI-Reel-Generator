import { useRef, useState } from "react";

function MediaUploader({
  onFilesSelected,
  acceptedExtensions,
}) {
  const inputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);

  const accept = acceptedExtensions.join(",");

  const handleFiles = (files) => {
    if (!files || files.length === 0) {
      return;
    }

    onFilesSelected(files);
  };

  const handleInputChange = (event) => {
    handleFiles(event.target.files);

    // Allows selecting the same file again later.
    event.target.value = "";
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);

    handleFiles(event.dataTransfer.files);
  };

  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <span className="section-eyebrow">STEP 01</span>
          <h2>Add your media</h2>
        </div>

        <span className="file-count-label">
          Photos + Videos
        </span>
      </div>

      <div
        className={`upload-zone ${
          isDragging ? "upload-zone-dragging" : ""
        }`}
        onDragEnter={(event) => {
          event.preventDefault();
          setIsDragging(true);
        }}
        onDragOver={(event) => {
          event.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={(event) => {
          event.preventDefault();
          setIsDragging(false);
        }}
        onDrop={handleDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            inputRef.current?.click();
          }
        }}
      >
        <input
          ref={inputRef}
          type="file"
          hidden
          multiple
          accept={accept}
          onChange={handleInputChange}
        />

        <div className="upload-icon">
          <span>↑</span>
        </div>

        <h3>Drop your memories here</h3>

        <p>
          Drag photos and videos into this area,
          <br />
          or click to browse your computer.
        </p>

        <div className="supported-formats">
          <span>JPG</span>
          <span>PNG</span>
          <span>HEIC</span>
          <span>MP4</span>
          <span>MOV</span>
          <span>WEBM</span>
        </div>
      </div>
    </section>
  );
}

export default MediaUploader;