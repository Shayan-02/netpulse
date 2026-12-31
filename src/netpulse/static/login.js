document.querySelector("#login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.target));
  const error = document.querySelector("#login-error");
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST", headers: {"Content-Type":"application/json","X-NetPulse-Request":"1"},
      body: JSON.stringify(data)
    });
    if (!response.ok) throw new Error("Sign-in failed. Check credentials and retry later.");
    window.location.assign("/");
  } catch (e) { error.textContent = e.message; }
});
