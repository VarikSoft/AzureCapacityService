using System.Diagnostics;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc;

namespace AzureCapacityService.Controllers;

public sealed record QuotaReportInput(string? Name, decimal? Limit, decimal? Usage, string? DisplayName = null);
public sealed record QuotaReportRequest(List<QuotaReportInput>? Quotas, string? SubscriptionId = null, string? Region = null, bool IsDemo = false);
public sealed record QuotaReportSummary(int Total, int WarningCount, int CriticalCount, decimal AverageUtilizationPercent, string? ChartSvgBase64 = null, string? RiskSvgBase64 = null);

[ApiController]
[Route("api/reports")]
public sealed class ReportController : ControllerBase
{
    private readonly IConfiguration _configuration;
    private readonly IWebHostEnvironment _environment;

    public ReportController(IConfiguration configuration, IWebHostEnvironment environment)
    {
        _configuration = configuration;
        _environment = environment;
    }

    [HttpPost("preview")]
    public Task<IActionResult> Preview([FromBody] QuotaReportRequest request, CancellationToken token) =>
        Generate(request, "preview", token);

    [HttpPost("pdf")]
    public Task<IActionResult> Pdf([FromBody] QuotaReportRequest request, CancellationToken token) =>
        Generate(request, "pdf", token);

    private async Task<IActionResult> Generate(QuotaReportRequest request, string format, CancellationToken token)
    {
        if (request.Quotas is null || request.Quotas.Count > 10000)
            return BadRequest(new { error = "Quotas must contain at most 10000 items." });

        var runtimeRoot = Path.Combine(_environment.ContentRootPath, "python-runtime");
        // Select the real CPython binary, never a venv shim or symlink.
        var bundledPython = Directory.Exists(runtimeRoot)
            ? Directory.EnumerateDirectories(runtimeRoot, "cpython-*", SearchOption.TopDirectoryOnly)
                .Select(dir => Path.Combine(dir, "bin", "python3.12"))
                .FirstOrDefault(System.IO.File.Exists)
            : null;
        var python = _configuration["Reports:PythonExecutable"] ?? bundledPython ?? "python3";
        var runtimeDiagnostics = new
        {
            contentRoot = _environment.ContentRootPath,
            runtimeDirectoryExists = Directory.Exists(runtimeRoot),
            detectedPython = bundledPython,
            configuredPython = _configuration["Reports:PythonExecutable"],
            executable = python,
            executableExists = System.IO.File.Exists(python),
            runtimeEntries = Directory.Exists(runtimeRoot)
                ? Directory.EnumerateFileSystemEntries(runtimeRoot).Select(Path.GetFileName).Take(12).ToArray()
                : Array.Empty<string>()
        };
        // Azure Zip Deploy can strip executable permissions from bundled native binaries.
        // Prepare the deployed interpreter before attempting to start it.
        if (bundledPython is not null && python == bundledPython && OperatingSystem.IsLinux())
        {
            try
            {
                var mode = System.IO.File.GetUnixFileMode(bundledPython);
                System.IO.File.SetUnixFileMode(bundledPython,
                    mode | UnixFileMode.UserExecute | UnixFileMode.GroupExecute | UnixFileMode.OtherExecute);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                return StatusCode(503, new { error = "Bundled Python cannot be made executable.", detail = ex.Message });
            }
        }
        var script = Path.Combine(_environment.ContentRootPath, "python", "web_report.py");
        if (!System.IO.File.Exists(script))
            return StatusCode(503, new { error = "Python reporting script is not deployed." });

        using var process = new Process();
        process.StartInfo = new ProcessStartInfo(python)
        {
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true
        };
        var packages = Path.Combine(_environment.ContentRootPath, "python_packages");
        if (Directory.Exists(packages))
            process.StartInfo.Environment["PYTHONPATH"] = packages;
        process.StartInfo.ArgumentList.Add(script);
        process.StartInfo.ArgumentList.Add("--format");
        process.StartInfo.ArgumentList.Add(format);
        try
        {
            process.Start();
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
            timeout.CancelAfter(TimeSpan.FromSeconds(60));
            var stderrTask = process.StandardError.ReadToEndAsync(timeout.Token);
            var output = new MemoryStream();
            var outputTask = process.StandardOutput.BaseStream.CopyToAsync(output, timeout.Token);
            await process.StandardInput.WriteAsync(JsonSerializer.Serialize(request, new JsonSerializerOptions(JsonSerializerDefaults.Web)));
            process.StandardInput.Close();
            await Task.WhenAll(outputTask, process.WaitForExitAsync(timeout.Token));
            var stderr = await stderrTask;
            if (process.ExitCode != 0)
                return StatusCode(502, new { error = "Python report generation failed.", detail = stderr[..Math.Min(stderr.Length, 500)] });
            if (format == "pdf")
                return File(output.ToArray(), "application/pdf", "azure-capacity-report.pdf");
            // Forward all fields generated by Python (including charts), without
            // restricting them to a C# DTO or silently dropping new report fields.
            var previewJson = Encoding.UTF8.GetString(output.ToArray());
            using (JsonDocument.Parse(previewJson))
            {
                return Content(previewJson, "application/json", Encoding.UTF8);
            }
        }
        catch (System.ComponentModel.Win32Exception ex)
        {
            return StatusCode(503, new
            {
                error = "Python process could not start.",
                detail = ex.Message,
                nativeErrorCode = ex.NativeErrorCode,
                runtime = runtimeDiagnostics
            });
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            if (!process.HasExited) process.Kill(true);
            return StatusCode(504, new { error = "Python report generation timed out." });
        }
    }
}
