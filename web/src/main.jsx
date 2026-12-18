import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import ErrorBoundary from "./ErrorBoundary.jsx";
import "./styles.css";

const savedTheme = localStorage.getItem("sipac_modo");
const initialTheme = savedTheme === "claro" ? "claro" : "oscuro";

document.documentElement.setAttribute("data-tema", initialTheme);
const themeMeta = document.querySelector('meta[name="theme-color"]');
if (themeMeta) {
  themeMeta.setAttribute("content", initialTheme === "claro" ? "#0a192e" : "#060a12");
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
