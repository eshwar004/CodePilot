import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { RepositoryProvider } from "./context/RepositoryContext";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <RepositoryProvider>
        <App />
      </RepositoryProvider>
    </BrowserRouter>
  </React.StrictMode>,
);
