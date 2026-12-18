import React from "react";

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message ? String(error.message).slice(0, 220) : "Error inesperado de interfaz.",
    };
  }

  componentDidCatch(error, info) {
    try {
      console.error("SIPAC UI ErrorBoundary:", error, info?.componentStack || "");
    } catch {
      // ignore console issues
    }
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "24px",
          background: "#060a12",
          color: "#e6ebf3",
          fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif",
        }}
      >
        <div
          style={{
            maxWidth: "460px",
            width: "100%",
            background: "#0f1726",
            border: "1px solid #26344d",
            borderRadius: "6px",
            padding: "22px",
          }}
        >
          <div style={{ fontSize: "0.75rem", letterSpacing: "0.06em", color: "#93a4be", marginBottom: "6px" }}>
            SIPAC COAHUILA · RECUPERACIÓN
          </div>
          <h1 style={{ fontSize: "1.1rem", margin: "0 0 8px 0" }}>
            Se interrumpió la vista del tablero
          </h1>
          <p style={{ fontSize: "0.84rem", color: "#a9b7cc", margin: "0 0 14px 0", lineHeight: 1.45 }}>
            Los datos y el escaneo en segundo plano siguen activos. Recarga la pestaña para restablecer la sesión.
          </p>
          {this.state.message && (
            <pre
              style={{
                fontSize: "0.72rem",
                background: "#080d17",
                border: "1px solid #1e2a40",
                borderRadius: "4px",
                padding: "8px 10px",
                color: "#fca5a5",
                overflowX: "auto",
                margin: "0 0 16px 0",
                whiteSpace: "pre-wrap",
              }}
            >
              {this.state.message}
            </pre>
          )}
          <button
            type="button"
            onClick={this.handleReload}
            style={{
              height: "34px",
              padding: "0 14px",
              borderRadius: "4px",
              border: "1px solid #2d62a8",
              background: "#1b4b8a",
              color: "#ffffff",
              fontWeight: 600,
              fontSize: "0.82rem",
              cursor: "pointer",
            }}
          >
            Recargar tablero
          </button>
        </div>
      </div>
    );
  }
}
