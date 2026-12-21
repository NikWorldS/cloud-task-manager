const form = document.querySelector("#task-form");
const input = document.querySelector("#task-title");
const list = document.querySelector("#tasks");
const status = document.querySelector("#status");

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.error || `Request failed: ${response.status}`);
  }
  return response.status === 204 ? null : response.json();
}

function render(tasks) {
  list.replaceChildren();
  tasks.forEach((task) => {
    const item = document.createElement("li");
    if (task.completed) item.classList.add("done");

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = task.completed;
    checkbox.addEventListener("change", () =>
      update(task.id, { completed: checkbox.checked }).catch(showError)
    );

    const title = document.createElement("span");
    title.textContent = task.title;

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
    remove.textContent = "Delete";
    remove.addEventListener("click", () => deleteTask(task.id).catch(showError));

    item.append(checkbox, title, remove);
    list.append(item);
  });
}

function showError(error) {
  status.textContent = error.message;
}

async function load() {
  try {
    render(await api("/api/tasks"));
    status.textContent = "";
  } catch (error) {
    showError(error);
  }
}

async function update(id, changes) {
  await api(`/api/tasks/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify(changes),
  });
  await load();
}

async function deleteTask(id) {
  await api(`/api/tasks/${encodeURIComponent(id)}`, { method: "DELETE" });
  await load();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/api/tasks", { method: "POST", body: JSON.stringify({ title: input.value }) });
    input.value = "";
    await load();
  } catch (error) {
    showError(error);
  }
});

load();
