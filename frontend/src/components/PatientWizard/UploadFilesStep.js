
import {
  FileImage,
  FileText,
  UploadCloud,
  ShieldCheck,
  X,
} from "lucide-react";

import "../PatientForm/PatientForm.css";

export default function UploadFilesStep({
  xrayFile,
  pdfFile,
  onFileChange,
  onRemoveFile,
  formatFileSize,
}) {
  return (
    <section className="form-section wizard-form-section">
      <div className="section-heading">
        <div className="section-icon documents-icon">
          <FileText size={20} />
        </div>

        <div>
          <span className="section-number">03 / MEDICAL FILES</span>
          <h3>Upload Medical Documents</h3>
          <p>Add an X-ray image or an existing medical report.</p>
        </div>
      </div>

      <div className="upload-grid">
        <div className="upload-card">
          <div className="upload-card-top">
            <div className="upload-icon xray-upload-icon">
              <FileImage size={23} />
            </div>
            <span className="file-type">IMAGE</span>
          </div>

          <h4>Chest X-ray</h4>
          <p>Upload a chest X-ray image for analysis.</p>

          <label htmlFor="xray-upload" className="upload-action">
            <UploadCloud size={17} />
            Choose image
          </label>

          <input
            id="xray-upload"
            className="hidden-file-input"
            type="file"
            accept=".png,.jpg,.jpeg,image/png,image/jpeg"
            onChange={(event) => onFileChange(event, "xray")}
          />

          {xrayFile && (
            <div className="selected-file">
              <FileImage size={17} />
              <div>
                <strong>{xrayFile.name}</strong>
                <small>{formatFileSize(xrayFile.size)}</small>
              </div>

              <button
                type="button"
                className="remove-file"
                onClick={() => onRemoveFile("xray")}
                aria-label="Remove X-ray file"
              >
                <X size={16} />
              </button>
            </div>
          )}

          <span className="file-hint">PNG or JPG · Max 10 MB</span>
        </div>

        <div className="upload-card">
          <div className="upload-card-top">
            <div className="upload-icon pdf-upload-icon">
              <FileText size={23} />
            </div>
            <span className="file-type">DOCUMENT</span>
          </div>

          <h4>Medical PDF Report</h4>
          <p>Upload an existing medical report.</p>

          <label htmlFor="pdf-upload" className="upload-action">
            <UploadCloud size={17} />
            Choose PDF
          </label>

          <input
            id="pdf-upload"
            className="hidden-file-input"
            type="file"
            accept=".pdf,application/pdf"
            onChange={(event) => onFileChange(event, "pdf")}
          />

          {pdfFile && (
            <div className="selected-file">
              <FileText size={17} />
              <div>
                <strong>{pdfFile.name}</strong>
                <small>{formatFileSize(pdfFile.size)}</small>
              </div>

              <button
                type="button"
                className="remove-file"
                onClick={() => onRemoveFile("pdf")}
                aria-label="Remove PDF file"
              >
                <X size={16} />
              </button>
            </div>
          )}

          <span className="file-hint">PDF only · Max 10 MB</span>
        </div>
      </div>

      <div className="privacy-note" style={{ marginTop: "22px" }}>
        <ShieldCheck size={17} />
        <span>
          Files will be uploaded securely when you start the analysis.
        </span>
      </div>
    </section>
  );
}
