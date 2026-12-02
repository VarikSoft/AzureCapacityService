using Microsoft.AspNetCore.Mvc;

namespace AzureCapacityService.Controllers;

public sealed record QuotaReportInput(string? Name, decimal Limit, decimal Usage);
public sealed record QuotaReportRequest(IReadOnlyList<QuotaReportInput>? Quotas);
public sealed record QuotaReportSummary(int Total, int WarningCount, int CriticalCount, decimal AverageUtilizationPercent);

[ApiController]
[Route("api/reports")]
public sealed class ReportController : ControllerBase
{
    [HttpPost("preview")]
    [ProducesResponseType(typeof(QuotaReportSummary), StatusCodes.Status200OK)]
    public IActionResult Preview([FromBody] QuotaReportRequest request)
    {
        if (request.Quotas is null || request.Quotas.Count > 10000)
            return BadRequest(new { error = "Quotas must be an array of at most 10000 items." });

        // Azure may return unavailable or sentinel values. Exclude these from utilization calculations.
        var percentages = request.Quotas
            .Where(q => q is not null && q.Limit > 0 && q.Usage >= 0)
            .Select(q => 100m * q.Usage / q.Limit)
            .ToArray();
        return Ok(new QuotaReportSummary(percentages.Length, percentages.Count(p => p >= 80m), percentages.Count(p => p >= 95m), percentages.Length == 0 ? 0m : Math.Round(percentages.Average(), 1)));
    }
}
