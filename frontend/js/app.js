const form = document.querySelector("#task-form");
const input = document.querySelector("#task-title");
const list = document.querySelector("#tasks");
const message = document.querySelector("#status");
const refresh = document.querySelector("#refresh");
const submit = form.querySelector("button");

let generation = 0;
let saving = false;
let ready = false;
let draftVersion = 0;

function controls() {
  submit.disabled = saving || !ready;
  refresh.disabled = saving;
  for (const control of list.querySelectorAll("input, button")) {
    control.disabled = saving || !ready;
  }
}

async function load() {
  if (saving) return;
  const request = ++generation;
  ready = false;
  controls();
  message.textContent = "Loading tasks…";
  try {
    const tasks = await taskApi.list();
    if (request !== generation) return;
    list.replaceChildren(...tasks.map(task => taskRow(task, save)));
    ready = true;
    message.textContent = tasks.length ? "" : "No tasks yet.";
  } catch (error) {
    if (request !== generation) return;
    message.textContent = "Could not load tasks. Use Refresh to retry.";
  } finally {
    if (request === generation) controls();
  }
}

// Allow typing during a write, but never overlap writes or replay an uncertain POST.
async function save(action) {
  if (saving || !ready) return;
  saving = true;
  controls();
  message.textContent = "Saving…";
  try {
    await action();
    message.textContent = list.childElementCount ? "" : "No tasks yet.";
  } catch (error) {
    if (!error.status || error.status >= 500 || error.status === 404) {
      ready = false;
      message.textContent = "Could not confirm the change. Refresh to check before retrying.";
    } else {
      message.textContent = error.message;
    }
  } finally {
    saving = false;
    controls();
  }
}

input.addEventListener("input", () => draftVersion++);
form.addEventListener("submit", event => {
  event.preventDefault();
  if (saving || !ready) return;
  const title = input.value.trim();
  if (!title) {
    message.textContent = "Enter a task title.";
    return;
  }
  const version = draftVersion;
  save(async () => {
    const task = await taskApi.create(title);
    list.append(taskRow(task, save));
    if (version === draftVersion) input.value = "";
  });
});

refresh.addEventListener("click", load);
load();
