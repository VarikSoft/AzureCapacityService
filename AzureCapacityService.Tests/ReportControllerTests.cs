using AzureCapacityService.Controllers;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc;
using Microsoft.Extensions.Configuration;
using Moq;

namespace AzureCapacityService.Tests;

public class ReportControllerTests
{
    private static ReportController CreateController(string contentRoot)
    {
        var env = new Mock<IWebHostEnvironment>();
        env.SetupGet(x => x.ContentRootPath).Returns(contentRoot);
        return new ReportController(new ConfigurationBuilder().Build(), env.Object);
    }

    [Fact]
    public async Task Preview_RejectsMissingQuotas()
    {
        var result = await CreateController(Path.GetTempPath()).Preview(
            new QuotaReportRequest(null), CancellationToken.None);
        Assert.IsType<BadRequestObjectResult>(result);
    }

    [Fact]
    public async Task Pdf_RejectsOversizedRequest()
    {
        var quotas = Enumerable.Repeat(new QuotaReportInput("x", 10, 5), 10001).ToList();
        var result = await CreateController(Path.GetTempPath()).Pdf(
            new QuotaReportRequest(quotas), CancellationToken.None);
        Assert.IsType<BadRequestObjectResult>(result);
    }

    [Fact]
    public async Task Preview_ReportsMissingPythonScript()
    {
        var result = await CreateController(Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString()))
            .Preview(new QuotaReportRequest(new List<QuotaReportInput>()), CancellationToken.None);
        var status = Assert.IsType<ObjectResult>(result);
        Assert.Equal(503, status.StatusCode);
    }
}
