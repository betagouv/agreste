(function () {
  "use strict";

  var WARNING_CLASS = "nomenclature-modality-warning";
  var WARNING_MESSAGE_CLASS = "nomenclature-modality-warning__message";
  var WARNING_ICON_CLASS = "nomenclature-modality-warning__icon";

  function i18n() {
    if (window.NOMENCLATURE_MODALITIES_I18N) {
      return window.NOMENCLATURE_MODALITIES_I18N;
    }
    var el = document.getElementById("nomenclature-modalities-i18n");
    if (el) {
      window.NOMENCLATURE_MODALITIES_I18N = JSON.parse(el.textContent);
      return window.NOMENCLATURE_MODALITIES_I18N;
    }
    return {};
  }

  function format(template, vars) {
    return String(template || "").replace(/%\((\w+)\)s/g, function (_, key) {
      return vars[key] != null ? String(vars[key]) : "";
    });
  }

  function lockHeadings(node) {
    if (!(node instanceof Element)) {
      return;
    }
    var inputs = [];
    if (node.matches("input.column-heading") && node.closest(".nomenclature-modalities")) {
      inputs.push(node);
    }
    node.querySelectorAll(".nomenclature-modalities input.column-heading").forEach(function (input) {
      inputs.push(input);
    });
    inputs.forEach(function (input) {
      input.readOnly = true;
      input.tabIndex = -1;
    });
  }

  function parseCode(code) {
    if (!code) {
      return null;
    }
    var parts = code.split(".");
    var parsed = [];
    for (var i = 0; i < parts.length; i++) {
      var part = parts[i];
      if (!/^[\x00-\x7F]*$/.test(part) || !/^\d+$/.test(part)) {
        return null;
      }
      parsed.push(parseInt(part, 10));
    }
    return parsed;
  }

  function formatCode(parsed) {
    return parsed.join(".");
  }

  function codeKey(parsed) {
    return parsed.join(".");
  }

  function compareCodes(a, b) {
    var n = Math.min(a.length, b.length);
    for (var i = 0; i < n; i++) {
      if (a[i] < b[i]) {
        return -1;
      }
      if (a[i] > b[i]) {
        return 1;
      }
    }
    if (a.length < b.length) {
      return -1;
    }
    if (a.length > b.length) {
      return 1;
    }
    return 0;
  }

  function cellInput(row, columnIndex) {
    var cell = row.children[columnIndex];
    if (!cell) {
      return null;
    }
    return cell.querySelector("input:not([type='hidden'])");
  }

  function fieldRoot(input) {
    return input.closest("[data-field]");
  }

  function warningMessageId(input) {
    return (input.id || input.name || "field") + "-nomenclature-warning";
  }

  function clearDescribedBy(input, messageId) {
    var current = input.getAttribute("aria-describedby");
    if (!current) {
      return;
    }
    var next = current
      .split(/\s+/)
      .filter(function (id) {
        return id && id !== messageId;
      })
      .join(" ");
    if (next) {
      input.setAttribute("aria-describedby", next);
    } else {
      input.removeAttribute("aria-describedby");
    }
  }

  function setDescribedBy(input, messageId) {
    var current = input.getAttribute("aria-describedby");
    var ids = current ? current.split(/\s+/).filter(Boolean) : [];
    if (ids.indexOf(messageId) === -1) {
      ids.push(messageId);
    }
    input.setAttribute("aria-describedby", ids.join(" "));
  }

  /** Mirror Wagtail telepath FieldBlock.setError for the cell widget. */
  function setFieldError(input, text) {
    var field = fieldRoot(input);
    if (!field) {
      return;
    }
    var errors = field.querySelector("[data-field-errors]");
    if (!errors) {
      return;
    }
    errors.querySelectorAll(".error-message").forEach(function (el) {
      el.remove();
    });
    var icon = errors.querySelector(".icon");
    if (text) {
      field.classList.add("w-field--error");
      input.setAttribute("aria-invalid", "true");
      if (icon) {
        icon.removeAttribute("hidden");
      }
      var message = document.createElement("p");
      message.className = "error-message";
      message.textContent = text;
      errors.appendChild(message);
    } else {
      field.classList.remove("w-field--error");
      input.removeAttribute("aria-invalid");
      if (icon) {
        icon.setAttribute("hidden", "true");
      }
    }
  }

  function ensureWarningSlot(field) {
    var existing = field.querySelector("." + WARNING_CLASS);
    if (existing) {
      return existing;
    }
    var slot = document.createElement("div");
    slot.className = WARNING_CLASS;
    slot.hidden = true;

    var icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("class", "icon icon-info-circle " + WARNING_ICON_CLASS);
    icon.setAttribute("aria-hidden", "true");
    var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#icon-info-circle");
    icon.appendChild(use);
    slot.appendChild(icon);

    var sr = document.createElement("span");
    sr.className = "w-sr-only";
    sr.textContent = i18n().warningLabel || "Warning";
    slot.appendChild(sr);

    var message = document.createElement("p");
    message.className = WARNING_MESSAGE_CLASS;
    slot.appendChild(message);

    var errors = field.querySelector("[data-field-errors]");
    if (errors && errors.nextSibling) {
      field.insertBefore(slot, errors.nextSibling);
    } else if (errors) {
      errors.after(slot);
    } else {
      field.insertBefore(slot, field.firstChild);
    }
    return slot;
  }

  function setFieldWarning(input, text) {
    var field = fieldRoot(input);
    if (!field) {
      return;
    }
    var slot = ensureWarningSlot(field);
    var message = slot.querySelector("." + WARNING_MESSAGE_CLASS);
    var messageId = warningMessageId(input);
    message.id = messageId;

    if (text && !field.classList.contains("w-field--error")) {
      message.textContent = text;
      slot.hidden = false;
      setDescribedBy(input, messageId);
    } else {
      message.textContent = "";
      slot.hidden = true;
      clearDescribedBy(input, messageId);
    }
  }

  function clearFieldMessages(input, options) {
    if (options.applyErrors) {
      setFieldError(input, "");
    }
    if (options.applyWarnings) {
      setFieldWarning(input, "");
    }
  }

  function validateTable(table, options) {
    options = options || {};
    var applyErrors = options.applyErrors !== false;
    var applyWarnings = options.applyWarnings !== false;
    var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
    var msgs = i18n();
    var entries = [];

    rows.forEach(function (row, index) {
      var codeInput = cellInput(row, 1);
      var nameInput = cellInput(row, 2);
      if (!codeInput || !nameInput) {
        return;
      }
      var code = (codeInput.value || "").trim();
      var name = (nameInput.value || "").trim();
      entries.push({
        row: row,
        line: index + 1,
        codeInput: codeInput,
        nameInput: nameInput,
        code: code,
        name: name,
        parsed: parseCode(code),
      });
    });

    var seen = {};
    var previous = null;

    entries.forEach(function (entry) {
      clearFieldMessages(entry.codeInput, { applyErrors: applyErrors, applyWarnings: applyWarnings });
      clearFieldMessages(entry.nameInput, { applyErrors: applyErrors, applyWarnings: applyWarnings });

      if (!entry.code && !entry.name) {
        return;
      }

      var codeError = null;
      var nameError = null;
      var codeWarning = null;

      if (!entry.name) {
        nameError = msgs.required || "This field is required.";
      }

      if (!entry.code) {
        codeError = msgs.required || "This field is required.";
      } else if (entry.parsed === null) {
        codeError = format(msgs.malformed, { code: entry.code });
      } else {
        var key = codeKey(entry.parsed);
        if (Object.prototype.hasOwnProperty.call(seen, key)) {
          codeError = format(msgs.duplicate, { code: entry.code, earlier: seen[key] });
        } else if (previous !== null && compareCodes(entry.parsed, previous.parsed) <= 0) {
          codeError = format(msgs.outOfOrder, {
            code: entry.code,
            earlier: previous.line,
            earlier_code: previous.code,
          });
        } else {
          if (entry.parsed.length > 1) {
            var parent = entry.parsed.slice(0, -1);
            var parentKey = codeKey(parent);
            if (!Object.prototype.hasOwnProperty.call(seen, parentKey)) {
              codeWarning = format(msgs.missingParent, {
                code: entry.code,
                parent: formatCode(parent),
              });
            }
          }
          seen[key] = entry.line;
          previous = { parsed: entry.parsed, line: entry.line, code: entry.code };
        }
      }

      if (applyErrors) {
        if (nameError) {
          setFieldError(entry.nameInput, nameError);
        }
        if (codeError) {
          setFieldError(entry.codeInput, codeError);
        }
      }

      if (applyWarnings && codeWarning && !codeError) {
        // If the server already painted an error on this cell, keep it and skip the warning.
        var codeField = fieldRoot(entry.codeInput);
        if (!codeField || !codeField.classList.contains("w-field--error")) {
          setFieldWarning(entry.codeInput, codeWarning);
        }
      }
    });
  }

  function validateAll(options) {
    document.querySelectorAll(".nomenclature-modalities").forEach(function (table) {
      validateTable(table, options);
    });
  }

  function shouldValidateAddedNode(node) {
    if (!(node instanceof Element)) {
      return false;
    }
    if (node.classList.contains(WARNING_CLASS) || node.classList.contains("error-message")) {
      return false;
    }
    return Boolean(
      node.matches(".nomenclature-modalities, .nomenclature-modalities *") ||
        node.querySelector(".nomenclature-modalities")
    );
  }

  function start() {
    lockHeadings(document.body);
    // Leave Wagtail save-time errors alone; only paint soft warnings on first load.
    validateAll({ applyErrors: false, applyWarnings: true });

    document.body.addEventListener("input", function (event) {
      var target = event.target;
      if (!(target instanceof Element)) {
        return;
      }
      var table = target.closest(".nomenclature-modalities");
      if (table) {
        validateTable(table, { applyErrors: true, applyWarnings: true });
      }
    });

    var observer = new MutationObserver(function (records) {
      var needsValidate = false;
      records.forEach(function (record) {
        record.addedNodes.forEach(function (node) {
          lockHeadings(node);
          if (shouldValidateAddedNode(node)) {
            needsValidate = true;
          }
        });
      });
      if (needsValidate) {
        validateAll({ applyErrors: true, applyWarnings: true });
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
