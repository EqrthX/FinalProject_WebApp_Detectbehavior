import { Navigate, Route, Routes } from "react-router-dom";
import "./index.css";
import LoginPage from "./pages/LoginPage.jsx";
import ForgotPasswordPage from "./pages/ForgotPasswordPage.jsx";
import ResetPasswordPage from "./pages/ResetPasswordPage.jsx";
// ----------------------------------------------------------
import AdminHomePage from "./pages/admin/AdminHomePage.jsx";
import AdminTeachingschedule from "./pages/admin/AdminTeachingschedule.jsx";
import AdminTeachers from "./pages/admin/AdminTeachers.jsx";
import AdminClassRoom from "./pages/admin/AdminClassRoom.jsx";

// -----------------------------------------------------------
import HomePage from "./pages/user/HomePage.jsx";
import TeachingSchedule from "./pages/user/TeachingSchedule.jsx";
import Record from "./pages/user/RecordPage.jsx";
import SummarizePage from "./pages/user/SummarizePage.jsx";
import ResultsPage from "./pages/user/ResultsPage.jsx";

import { Toaster } from "react-hot-toast";
import ProtectedRoute from "./components/ProtectedRoute.jsx";


function App() {
  return (
    <>
      <Toaster />
      <Routes>
        <Route path="/" element={<LoginPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        {/* User: logged-in teachers only */}
        <Route element={<ProtectedRoute allow={["teacher"]} />}>
          <Route path="/user/Homepage" element={<HomePage />} />
          <Route path="/user/TeachingSchedule" element={<TeachingSchedule />} />
          <Route path="/user/Record/:subjectId/:group" element={<Record />} />
          <Route path="/user/summarize/:subjectId/:group" element={<SummarizePage />} />
          <Route path="/user/ResultsPage" element={<ResultsPage />} />
        </Route>

        {/* Admin: logged-in admins only */}
        <Route element={<ProtectedRoute allow={["admin"]} />}>
          <Route path="/admin/AdminHomePage" element={<AdminHomePage />} />
          <Route path="/admin/AdminTeachingschedule" element={<AdminTeachingschedule />} />
          <Route path="/admin/AdminTeachers" element={<AdminTeachers />} />
          <Route path="/admin/AdminClassRoom/:id" element={<AdminClassRoom />} />
        </Route>

        {/* Unknown URL -> login page */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}

export default App;