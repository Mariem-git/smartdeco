document.querySelectorAll("[data-role]").forEach((r) => r.addEventListener("change", () => {
  document.getElementById("architect-fields").hidden = document.querySelector("[data-role]:checked").value !== "ARCHITECT";
}));
