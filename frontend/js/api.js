const taskApi = (() => {
  async function request(method, id, data) {
    const path = id == null ? "/api/tasks" : "/api/tasks/" + encodeURIComponent(id);
    const options = { method, signal: AbortSignal.timeout(15000) };
    if (data) {
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify(data);
    }
    let response = await fetch(path, options);
    // One retry within the original deadline. Never replay a write.
    if (method === "GET" && [502, 503, 504].includes(response.status)) {
      await new Promise(resolve => setTimeout(resolve, 300));
      response = await fetch(path, options);
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const error = new Error(body?.error || "Request failed (" + response.status + ")");
      error.status = response.status;
      throw error;
    }
    return response.status === 204 ? null : response.json();
  }

  return {
    list: () => request("GET"),
    create: title => request("POST", null, { title }),
    complete: (id, completed) => request("PUT", id, { completed }),
    remove: id => request("DELETE", id),
  };
})();
