using AzureCapacityService.Controllers;
using Microsoft.AspNetCore.Mvc;

namespace AzureCapacityService.Tests;

public class ReportControllerTests
{
    [Fact]
    public void Preview_ReturnsSummary_ForValidQuotaValues()
    {
        var controller = new ReportController();
        var request = new QuotaReportRequest(new List<QuotaReportInput>
        {
            new("cores", 10m, 8m),
            new("storage", 20m, 19m),
            new("unknown", 0m, 0m),
            new(null, null, null)
        });

        var result = controller.Preview(request);
        var ok = Assert.IsType<OkObjectResult>(result.Result);
        var summary = Assert.IsType<QuotaReportSummary>(ok.Value);

        Assert.Equal(2, summary.Total);
        Assert.Equal(2, summary.WarningCount);
        Assert.Equal(1, summary.CriticalCount);
        Assert.Equal(87.5m, summary.AverageUtilizationPercent);
    }

    [Fact]
    public void Preview_ReturnsEmptySummary_WhenNoUsableQuotas()
    {
        var result = new ReportController().Preview(
            new QuotaReportRequest(new List<QuotaReportInput> { new("unknown", 0, 0) }));

        var ok = Assert.IsType<OkObjectResult>(result.Result);
        var summary = Assert.IsType<QuotaReportSummary>(ok.Value);
        Assert.Equal(0, summary.Total);
        Assert.Equal(0m, summary.AverageUtilizationPercent);
    }

    [Fact]
    public void Preview_RejectsMissingQuotas()
    {
        var result = new ReportController().Preview(new QuotaReportRequest(null));
        Assert.IsType<BadRequestObjectResult>(result.Result);
    }
}
