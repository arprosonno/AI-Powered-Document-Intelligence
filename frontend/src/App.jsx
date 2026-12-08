const API_BASE = "http://127.0.0.1:8000/api";
const { useState, useEffect } = React;

function App() {
  const [files, setFiles] = useState([]);
  const [docs, setDocs] = useState([]);
  const [selectedDoc, setSelectedDoc] = useState(null);
  const [editForm, setEditForm] = useState({});
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [searchResults, setSearchResults] = useState([]);
  const [statusMsg, setStatusMsg] = useState("");

  async function fetchDocs() {
    const res = await fetch(`${API_BASE}/documents`);
    if (res.ok) {
      const data = await res.json();
      setDocs(data);
    }
  }

  async function selectDoc(id) {
    const res = await fetch(`${API_BASE}/documents/${id}`);
    if (res.ok) {
      const detail = await res.json();
      setSelectedDoc(detail);
      setEditForm({
        invoice_number: detail.extracted_data?.invoice_number ?? "",
        supplier_name: detail.extracted_data?.supplier_name ?? "",
        customer_name: detail.extracted_data?.customer_name ?? "",
        subtotal: detail.extracted_data?.subtotal ?? "",
        tax: detail.extracted_data?.tax ?? "",
        total: detail.extracted_data?.total ?? "",
        currency: detail.extracted_data?.currency ?? "",
      });
    }
  }

  useEffect(() => {
    fetchDocs();
  }, []);

  async function handleUpload(e) {
    e.preventDefault();
    if (!files.length) return;
    const formData = new FormData();
    for (const f of files) formData.append("files", f);
    setStatusMsg("Uploading and queuing background jobs...");
    const res = await fetch(`${API_BASE}/documents/upload`, { method: "POST", body: formData });
    if (res.ok) {
      setStatusMsg("Uploaded! Processing in background...");
      setTimeout(async () => {
        await fetchDocs();
        setStatusMsg("List refreshed.");
      }, 600);
    } else {
      setStatusMsg("Upload failed.");
    }
  }

  async function handleSaveCorrections(e) {
    e.preventDefault();
    if (!selectedDoc) return;
    const payload = {
      extracted_data: {
        invoice_number: editForm.invoice_number || null,
        supplier_name: editForm.supplier_name || null,
        customer_name: editForm.customer_name || null,
        subtotal: editForm.subtotal === "" ? null : Number(editForm.subtotal),
        tax: editForm.tax === "" ? null : Number(editForm.tax),
        total: editForm.total === "" ? null : Number(editForm.total),
        currency: editForm.currency || null,
      },
      reviewer_note: "Updated via web UI",
    };
    const res = await fetch(`${API_BASE}/documents/${selectedDoc.id}/corrections`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      const updated = await res.json();
      setSelectedDoc(updated);
      await fetchDocs();
      setStatusMsg("Corrections saved & re-validated.");
    }
  }

  async function handleReprocess(id) {
    const res = await fetch(`${API_BASE}/documents/${id}/reprocess`, { method: "POST" });
    if (res.ok) {
      setStatusMsg("Reprocessing job queued...");
      setTimeout(async () => {
        await fetchDocs();
        await selectDoc(id);
      }, 600);
    }
  }

  async function handleSearch(e) {
    e.preventDefault();
    const params = new URLSearchParams({ q: query, mode });
    const res = await fetch(`${API_BASE}/search?${params.toString()}`);
    if (res.ok) {
      setSearchResults(await res.json());
    }
  }

  return (
    <div className="container">
      <h1>AI-Powered Document Intelligence</h1>
      {statusMsg && <div className="card"><strong>Status:</strong> {statusMsg}</div>}

      <div className="card">
        <h3>1. Upload Documents (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV)</h3>
        <form className="row" onSubmit={handleUpload}>
          <input type="file" multiple onChange={(e) => setFiles(Array.from(e.target.files || []))} />
          <button type="submit">Upload & Process</button>
          <button type="button" className="secondary" onClick={fetchDocs}>Refresh List</button>
        </form>
      </div>

      <div className="card">
        <h3>2. Search Documents (Keyword / Semantic / Hybrid)</h3>
        <form className="row" onSubmit={handleSearch}>
          <input
            type="text"
            placeholder="Search supplier, invoice #, or topic..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="hybrid">Hybrid</option>
            <option value="keyword">Keyword</option>
            <option value="semantic">Semantic</option>
          </select>
          <button type="submit">Search</button>
        </form>
        {searchResults.length > 0 && (
          <div style={{ marginTop: 12 }}>
            {searchResults.map((r) => (
              <div key={r.document_id} className="doc-item" onClick={() => selectDoc(r.document_id)}>
                <strong>{r.filename}</strong> (score: {r.score}) — <span>{r.snippet}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid">
        <div className="card">
          <h3>3. Processed Documents ({docs.length})</h3>
          {docs.map((d) => (
            <div
              key={d.id}
              className={`doc-item ${selectedDoc?.id === d.id ? "active" : ""}`}
              onClick={() => selectDoc(d.id)}
            >
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>{d.filename}</strong>
                <span className={d.needs_manual_review ? "badge-warn" : "badge-ok"}>
                  {d.needs_manual_review ? "Needs Review" : d.status}
                </span>
              </div>
              <div style={{ fontSize: 13, color: "#475569", marginTop: 4 }}>
                Inv: {d.invoice_number || "N/A"} | Supplier: {d.supplier_name || "N/A"} | Total: {d.total ?? "N/A"} {d.currency || ""}
              </div>
            </div>
          ))}
        </div>

        <div className="card">
          <h3>4. Inspect, Correct & Reprocess</h3>
          {!selectedDoc ? (
            <p>Select a document on the left to inspect extracted fields, validation flags, and history.</p>
          ) : (
            <div>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
                <strong>{selectedDoc.filename}</strong>
                <button type="button" className="secondary" onClick={() => handleReprocess(selectedDoc.id)}>
                  Reprocess Job
                </button>
              </div>
              {selectedDoc.error_message && (
                <p style={{ color: "#b91c1c" }}><strong>Error:</strong> {selectedDoc.error_message}</p>
              )}
              <form onSubmit={handleSaveCorrections}>
                <div className="row" style={{ marginBottom: 8 }}>
                  <input placeholder="Invoice #" value={editForm.invoice_number || ""} onChange={(e) => setEditForm({ ...editForm, invoice_number: e.target.value })} />
                  <input placeholder="Supplier" value={editForm.supplier_name || ""} onChange={(e) => setEditForm({ ...editForm, supplier_name: e.target.value })} />
                  <input placeholder="Customer" value={editForm.customer_name || ""} onChange={(e) => setEditForm({ ...editForm, customer_name: e.target.value })} />
                </div>
                <div className="row" style={{ marginBottom: 8 }}>
                  <input type="number" step="any" placeholder="Subtotal" value={editForm.subtotal ?? ""} onChange={(e) => setEditForm({ ...editForm, subtotal: e.target.value })} />
                  <input type="number" step="any" placeholder="Tax" value={editForm.tax ?? ""} onChange={(e) => setEditForm({ ...editForm, tax: e.target.value })} />
                  <input type="number" step="any" placeholder="Total" value={editForm.total ?? ""} onChange={(e) => setEditForm({ ...editForm, total: e.target.value })} />
                  <input placeholder="Currency" value={editForm.currency || ""} onChange={(e) => setEditForm({ ...editForm, currency: e.target.value })} />
                </div>
                <button type="submit">Save Corrections & Re-Validate</button>
              </form>

              <h4 style={{ marginTop: 14 }}>Validation Report</h4>
              <pre>{JSON.stringify(selectedDoc.validation_report, null, 2)}</pre>

              <h4>Processing History</h4>
              <pre>{JSON.stringify(selectedDoc.processing_history, null, 2)}</pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);