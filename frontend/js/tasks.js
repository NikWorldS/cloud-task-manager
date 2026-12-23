function taskRow(task, save) {
  const item = document.createElement("li");
  const checkbox = document.createElement("input");
  const title = document.createElement("span");
  const remove = document.createElement("button");
  checkbox.type = "checkbox";
  remove.type = "button";
  remove.className = "secondary";
  remove.textContent = "Delete";
  item.append(checkbox, title, remove);

  function display(saved) {
    task = saved;
    checkbox.checked = saved.completed;
    checkbox.setAttribute("aria-label", "Complete " + saved.title);
    title.textContent = saved.title;
    item.classList.toggle("done", saved.completed);
  }

  checkbox.addEventListener("change", () => {
    const requested = checkbox.checked;
    checkbox.checked = task.completed;
    save(async () => display(await taskApi.complete(task.id, requested)));
  });
  remove.addEventListener("click", () => save(async () => {
    await taskApi.remove(task.id);
    item.remove();
  }));
  display(task);
  return item;
}
