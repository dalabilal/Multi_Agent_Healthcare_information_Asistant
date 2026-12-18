
import { useState } from "react";
import { MessageCircle, Send, BookOpen, ExternalLink } from "lucide-react";
import "./MedicalQuestion.css";

function MedicalQuestion({ apiUrl, patientId }) {
  const [question, setQuestion] = useState("");
  const [response, setResponse] = useState(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();

    const cleanQuestion = question.trim();

    if (!cleanQuestion || isLoading) return;

    setIsLoading(true);
    setError("");
    setResponse(null);

    try {
      const payload = {
        question: cleanQuestion,
      };

      if (patientId) {
        payload.patient_id = patientId;
      }

      const result = await fetch(`${apiUrl}/chat`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!result.ok) {
        let message = `Request failed with status ${result.status}`;

        try {
          const data = await result.json();
          if (typeof data.detail === "string") {
            message = data.detail;
          }
        } catch {
          // Keep the default error message.
        }

        throw new Error(message);
      }

      const data = await result.json();
      setResponse(data);
    } catch (requestError) {
      setError(
        requestError.message || "Unable to process your question."
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <section className="medical-question-section">
      <div className="medical-question-heading">
        <div className="medical-question-icon">
          <MessageCircle size={21} />
        </div>

        <div>
          <h2>Ask a Medical Question</h2>
          <p>
            Ask about medical topics using the verified knowledge base.
          </p>
        </div>
      </div>

      <form className="medical-question-form" onSubmit={handleSubmit}>
        <label htmlFor="medical-question-input">
          Your question
        </label>

        <textarea
          id="medical-question-input"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="For example: What is pneumonia?"
          rows={3}
          maxLength={2000}
          disabled={isLoading}
        />

        <div className="medical-question-form-footer">
          <span>{question.length}/2000 characters</span>

          <button
            type="submit"
            disabled={!question.trim() || isLoading}
          >
            {isLoading ? (
              "Thinking..."
            ) : (
              <>
                <Send size={16} />
                Ask Question
              </>
            )}
          </button>
        </div>
      </form>

      {error && (
        <div className="medical-question-error" role="alert">
          {error}
        </div>
      )}

      {isLoading && (
        <div className="medical-question-loading">
          Searching verified medical information...
        </div>
      )}

      {response && (
        <div className="medical-question-result">
          <h3>Answer</h3>

          {response.answer ? (
            <div className="medical-question-answer">
              {response.answer}
            </div>
          ) : (
            <div className="medical-question-no-answer">
              An AI-generated answer is not available for this question.
            </div>
          )}

          {response.note && (
            <p className="medical-question-note">
              {response.note}
            </p>
          )}

          <div className="medical-question-sources">
            <h3>
              <BookOpen size={18} />
              Verified Sources ({response.passages?.length || 0})
            </h3>

            {response.passages?.length > 0 ? (
              response.passages.map((passage, index) => (
                <article
                  className="medical-source-card"
                  key={`${passage.source_id}-${passage.chunk_index}-${index}`}
                >
                  <h4>{passage.title || passage.source_name}</h4>

                  <p>{passage.text}</p>

                  <div className="medical-source-meta">
                    <span>
                      Source ID: {passage.source_id}
                    </span>

                    {passage.source_url && (
                      <a
                        href={passage.source_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        View source <ExternalLink size={13} />
                      </a>
                    )}
                  </div>
                </article>
              ))
            ) : (
              <p className="medical-question-empty-sources">
                No verified supporting passages were found.
              </p>
            )}
          </div>

          {response.patient_summary && (
            <div className="medical-question-patient-context">
              <strong>Patient context:</strong>
              <p>{response.patient_summary}</p>
            </div>
          )}

          <p className="medical-question-disclaimer">
            Educational information only. This is not medical advice
            and does not replace professional medical care.
          </p>
        </div>
      )}
    </section>
  );
}

export default MedicalQuestion;

