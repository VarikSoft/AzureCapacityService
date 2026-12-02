using Microsoft.AspNetCore.Mvc;

namespace AzureCapacityService.Controllers;

public sealed record QuotaReportInput(string Name, decimal Limit, decimal Usage);
public sealed record QuotaReportRequest(IReadOnlyList<QuotaReportInput> Quotas);
public sealed record QuotaReportSummary(int Total, int WarningCount, int CriticalCount, decimal AverageUtilizationPercent);

[ApiController]
[Route("api/reports")]
public sealed class ReportController : ControllerBase
{
    [HttpPost("preview")]
    [ProducesResponseType(typeof(QuotaReportSummary), StatusCodes.Status200OK)]
    public IActionResult Preview([FromBody] QuotaReportRequest request)
    {
        if (request.Quotas is null || request.Quotas.Count > 10000 || request.Quotas.Any(q => q is null || q.Limit < 0 || q.Usage < 0))
            return BadRequest(new { error = "Invalid quota report input" });
        var percentages = request.Quotas.Select(q => q.Limit > 0 ? 100m * q.Usage / q.Limit : 0m).ToArray();
        return Ok(new QuotaReportSummary(percentages.Length, percentages.Count(p => p >= 80m), percentages.Count(p => p >= 95m), percentages.Length == 0 ? 0m : Math.Round(percentages.Average(), 1)));
    }
}
