// Exposes the C++ SDK to Python. All logic stays in C++; this file only converts types.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <configmesh/client.hpp>

namespace py = pybind11;
using configmesh::Client;
using configmesh::Evaluation;
using configmesh::Json;
using configmesh::Options;
using configmesh::User;

namespace {

std::chrono::milliseconds to_milliseconds(double seconds, const char* name) {
  // Also rejects NaN. The C++ client checks the exact limits.
  if (!(seconds > 0 && seconds < 1e6)) {
    throw py::value_error(std::string(name) + " must be positive");
  }
  return std::chrono::milliseconds(static_cast<std::int64_t>(seconds * 1000));
}

Json to_json(const py::handle& value) {
  // Protects the call stack from a list that contains itself.
  if (Py_EnterRecursiveCall(" while converting a value for ConfigMesh") != 0) {
    throw py::error_already_set();
  }
  struct Leave {
    ~Leave() { Py_LeaveRecursiveCall(); }
  } leave;

  if (value.is_none()) return nullptr;
  if (py::isinstance<py::bool_>(value)) return value.cast<bool>();  // Before int: bool is an int.
  if (py::isinstance<py::int_>(value)) return value.cast<std::int64_t>();
  if (py::isinstance<py::float_>(value)) return value.cast<double>();
  if (py::isinstance<py::str>(value)) return value.cast<std::string>();
  if (py::isinstance<py::list>(value) || py::isinstance<py::tuple>(value)) {
    Json list = Json::array();
    for (const py::handle item : value) list.push_back(to_json(item));
    return list;
  }
  if (py::isinstance<py::dict>(value)) {
    Json object = Json::object();
    for (const auto& [key, item] : value.cast<py::dict>()) {
      if (!py::isinstance<py::str>(key)) throw py::type_error("keys must be strings");
      object[key.cast<std::string>()] = to_json(item);
    }
    return object;
  }
  throw py::type_error("unsupported type: " + py::str(py::type::of(value)).cast<std::string>());
}

py::object to_python(const Json& value) {
  switch (value.type()) {
    case Json::value_t::boolean:
      return py::bool_(value.get<bool>());
    case Json::value_t::number_integer:
      return py::int_(value.get<std::int64_t>());
    case Json::value_t::number_unsigned:
      return py::int_(value.get<std::uint64_t>());
    case Json::value_t::number_float:
      return py::float_(value.get<double>());
    case Json::value_t::string:
      return py::str(value.get_ref<const std::string&>());
    case Json::value_t::array: {
      py::list list;
      for (const Json& item : value) list.append(to_python(item));
      return list;
    }
    case Json::value_t::object: {
      py::dict object;
      for (const auto& [key, item] : value.items()) object[py::str(key)] = to_python(item);
      return object;
    }
    default:
      return py::none();
  }
}

User make_user(const std::optional<std::string>& user_id,
               const std::optional<py::dict>& attributes) {
  User user;
  user.id = user_id.value_or("");
  if (attributes) user.attributes = to_json(*attributes);
  return user;
}

}  // namespace

PYBIND11_MODULE(_native, module) {
  py::register_exception<configmesh::Error>(module, "ConfigMeshError", PyExc_RuntimeError);

  py::class_<Evaluation>(module, "Evaluation")
      .def_readonly("enabled", &Evaluation::enabled)
      .def_property_readonly("value", [](const Evaluation& self) { return to_python(self.value); })
      .def_property_readonly("reason",
                             [](const Evaluation& self) { return to_string(self.reason); })
      .def_readonly("bucket", &Evaluation::bucket)
      .def_readonly("rollout_percentage", &Evaluation::rollout_percentage)
      .def_readonly("rule_key", &Evaluation::rule_key)
      .def_readonly("config_version", &Evaluation::config_version);

  // The destructor waits for the background thread; other Python threads need not.
  py::class_<Client>(module, "Client", py::release_gil_before_calling_cpp_dtor())
      .def(py::init([](std::string base_url, std::string organization_id, std::string environment,
                       std::string api_key, double timeout_seconds, bool automatic_updates,
                       double reconcile_interval_seconds, std::string cache_directory) {
             Options options;
             options.base_url = std::move(base_url);
             options.organization_id = std::move(organization_id);
             options.environment = std::move(environment);
             options.api_key = std::move(api_key);
             options.timeout = to_milliseconds(timeout_seconds, "timeout_seconds");
             options.automatic_updates = automatic_updates;
             options.reconcile_interval =
                 to_milliseconds(reconcile_interval_seconds, "reconcile_interval_seconds");
             options.cache_directory = std::move(cache_directory);
             return std::make_unique<Client>(std::move(options));
           }),
           py::kw_only(), py::arg("base_url"), py::arg("organization_id"), py::arg("environment"),
           py::arg("api_key") = "", py::arg("timeout_seconds") = 5.0,
           py::arg("automatic_updates") = true, py::arg("reconcile_interval_seconds") = 30.0,
           py::arg("cache_directory") = "")
      // Releasing Python's global lock lets other threads work during the download.
      .def("initialize", &Client::initialize, py::call_guard<py::gil_scoped_release>())
      .def(
          "is_enabled",
          [](const Client& self, const std::string& flag_key,
             const std::optional<std::string>& user_id, const std::optional<py::dict>& attributes,
             bool fallback) {
            return self.is_enabled(flag_key, make_user(user_id, attributes), fallback);
          },
          py::arg("flag_key"), py::arg("user_id") = py::none(),
          py::arg("attributes") = py::none(), py::kw_only(), py::arg("fallback") = false)
      .def(
          "get_value",
          [](const Client& self, const std::string& flag_key,
             const std::optional<std::string>& user_id, const std::optional<py::dict>& attributes,
             const py::object& fallback) {
            return to_python(
                self.get_value(flag_key, make_user(user_id, attributes), to_json(fallback)));
          },
          py::arg("flag_key"), py::arg("user_id") = py::none(),
          py::arg("attributes") = py::none(), py::kw_only(), py::arg("fallback") = py::none())
      .def(
          "evaluate",
          [](const Client& self, const std::string& flag_key,
             const std::optional<std::string>& user_id, const std::optional<py::dict>& attributes) {
            return self.evaluate(flag_key, make_user(user_id, attributes));
          },
          py::arg("flag_key"), py::arg("user_id") = py::none(), py::arg("attributes") = py::none())
      .def_property_readonly("config_version", &Client::config_version)
      .def_property_readonly("receives_updates", &Client::receives_updates);
}
