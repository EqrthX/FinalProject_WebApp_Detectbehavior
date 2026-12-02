import { useEffect, useState } from "react";
import { Navigate, Outlet } from "react-router-dom";
import { supabase } from "../config/supabase";

// Where each role lands after login (and when it opens a page it may not see).
const HOME_BY_ROLE = {
  admin: "/admin/AdminHomePage",
  teacher: "/user/Homepage",
};

/**
 * Lets the child routes render only for a logged-in user with an allowed role.
 *
 * This guard only hides pages. The real protection is on the server:
 * the FastAPI checks (verify_token / required_admin) and Supabase RLS.
 * The role in localStorage can be edited by the user, which is fine here
 * because the data behind every admin page is still refused by the server.
 */
const ProtectedRoute = ({ allow }) => {
  // undefined = still checking, null = no session, object = logged in
  const [session, setSession] = useState(undefined);

  useEffect(() => {
    let active = true;
    supabase.auth.getSession().then(({ data }) => {
      if (active) setSession(data.session ?? null);
    });
    // Log out in another tab or token expiry -> back to the login page.
    const { data: listener } = supabase.auth.onAuthStateChange((_event, next) => {
      if (active) setSession(next ?? null);
    });
    return () => {
      active = false;
      listener.subscription.unsubscribe();
    };
  }, []);

  if (session === undefined) return null; // checking: render nothing, avoids a flash

  if (!session) return <Navigate to="/" replace />;

  const role = localStorage.getItem("role");
  if (!allow.includes(role)) {
    return <Navigate to={HOME_BY_ROLE[role] ?? "/"} replace />;
  }

  return <Outlet />;
};

export default ProtectedRoute;
