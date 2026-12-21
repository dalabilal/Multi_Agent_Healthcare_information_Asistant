import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, ExternalLink, X } from "lucide-react";
import { api, urls } from "../../services/api";

// Shows the cited page of the original document with the cited text highlighted
// (highlighting is done by the backend on the real PDF page).
export default function SourceModal({ patientId, source, onClose }) {
  const [page, setPage] = useState(source.page || 1);
  const [pageCount, setPageCount] = useState(null);
  const [imageState, setImageState] = useState("loading"); // loading | ready | error
  const closeRef = useRef(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    let alive = true;
    api.getFile(patientId, source.fileId)
      .then((f) => alive && setPageCount(f.page_count || null))
      .catch(() => {});
    return () => { alive = false; };
  }, [patientId, source.fileId]);

  useEffect(() => setImageState("loading"), [page]);

  // Highlight only on the page the finding was extracted from.
  const highlight = page === source.page ? source.excerpt : undefined;
  const src = urls.pageImage(patientId, source.fileId, page, highlight);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Source document"
        onClick={(e) => e.stopPropagation()}>
        <header className="modal-head">
          <div>
            <h3 className="wrap">{source.filename || "Source document"}</h3>
            <small className="muted">
              Page {page}{pageCount ? ` of ${pageCount}` : ""}
              {source.page && page !== source.page ? ` (cited on page ${source.page})` : ""}
            </small>
          </div>
          <button ref={closeRef} type="button" className="btn btn-small btn-ghost" aria-label="Close" onClick={onClose}>
            <X size={16} />
          </button>
        </header>

        {source.excerpt && (
          <blockquote className="source-excerpt wrap">“{source.excerpt}”</blockquote>
        )}

        <div className="page-nav">
          <button type="button" className="btn btn-small btn-ghost" disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)} aria-label="Previous page"><ChevronLeft size={16} /></button>
          <span>Page {page}</span>
          <button type="button" className="btn btn-small btn-ghost"
            disabled={pageCount ? page >= pageCount : false}
            onClick={() => setPage((p) => p + 1)} aria-label="Next page"><ChevronRight size={16} /></button>
          <a className="btn btn-small btn-ghost" href={urls.fileContent(patientId, source.fileId)} target="_blank" rel="noreferrer">
            <ExternalLink size={14} /> Open original file
          </a>
        </div>

        <div className="page-viewer scroll-region">
          {imageState === "loading" && <p className="muted" role="status">Rendering page…</p>}
          {imageState === "error" ? (
            <p className="form-error" role="alert">
              This page could not be shown (only PDF pages can be previewed). Use “Open original file”.
            </p>
          ) : (
            <img key={src} src={src} alt={`Page ${page} of ${source.filename || "document"}`}
              className={imageState === "ready" ? "" : "img-hidden"}
              onLoad={() => setImageState("ready")} onError={() => setImageState("error")} />
          )}
        </div>
      </div>
    </div>
  );
}
