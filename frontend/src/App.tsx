import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { SessionProvider, useSession } from "./lib/session";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import Explorer from "./pages/Explorer";
import Compare from "./pages/Compare";
import Bills, { BillDetail } from "./pages/Bills";
import States from "./pages/States";
import Dashboard from "./pages/Dashboard";
import Login from "./pages/Login";

function Routed() {
  const { ready } = useSession();
  if (!ready) return <Spinner />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Explorer />} />
        <Route path="compare" element={<Compare />} />
        <Route path="bills" element={<Bills />} />
        <Route path="bills/:id" element={<BillDetail />} />
        <Route path="states" element={<States />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="login" element={<Login />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <SessionProvider>
      <BrowserRouter>
        <Routed />
      </BrowserRouter>
    </SessionProvider>
  );
}
