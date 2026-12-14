using Azure.Identity;
using Azure.ResourceManager;
using Azure.Core.Pipeline;
using Azure.Security.KeyVault.Secrets;

using AzureCapacityService.Clients;
using AzureCapacityService.Services;
using AzureCapacityService.Exceptions;
using AzureCapacityService.Options;

var builder = WebApplication.CreateBuilder(args);

var credential = new DefaultAzureCredential(); // For local development (when we will go production -> ManagedIdentityCredential)
builder.Services.Configure<AzureOptions>(
    builder.Configuration.GetSection("Azure"));

builder.Services.AddHttpClient("AzureSdk"); // I've decided not to broke current AzureQuotaClient but also try to integrate HttpClientFactory (so I could easily replace it with needed one in future updates) 

builder.Services.AddOpenApi();

/* HttpClientFactory is used to create the HTTP client used by the Azure SDK transport
This keeps HTTP client lifetime management centralized while preserving the existing ArmClient-based Azure SDK implementation */
builder.Services.AddSingleton<ArmClient>(sp =>
{
    var httpClientFactory = sp.GetRequiredService<IHttpClientFactory>();
    var httpClient = httpClientFactory.CreateClient("AzureSdk");

    var options = new ArmClientOptions
    {
        Transport = new HttpClientTransport(httpClient)
    };

    return new ArmClient(credential, default, options);
});

builder.Services.AddSingleton<SecretClient>(sp =>
{
    var vaultUri = builder.Configuration["KeyVault:VaultUri"]
                   ?? throw new InvalidOperationException(
                       "Key Vault URI is not configured.");

    return new SecretClient(
        new Uri(vaultUri),
        credential);
});

builder.Services.AddControllers(); // This says to AspNet that I have controllers in the project, so please register them
builder.Services.AddExceptionHandler<GlobalExceptionHandler>();
builder.Services.AddProblemDetails();

builder.Services.AddScoped<IQuotaService, QuotaService>(); // ASP.NET now registers that this service can be creatable
builder.Services.AddScoped<IAzureQuotaClient, AzureQuotaClient>();

builder.Services.AddScoped<IKeyVaultService, KeyVaultService>();

var app = builder.Build();
app.MapOpenApi();

app.UseSwaggerUI(options =>
{
    options.SwaggerEndpoint(
        "/openapi/v1.json",
        "Azure Capacity Service v1");
});

app.UseExceptionHandler(); // This says our app to use GlobalExceptionHandler
// Never cache the SPA shell; its hashed JS/CSS references change on each deployment.
// Azure/edge/browser caches may otherwise keep the old dashboard after a successful CD.
app.Use(async (context, next) =>
{
    context.Response.OnStarting(() =>
    {
        if (context.Response.ContentType?.StartsWith("text/html", StringComparison.OrdinalIgnoreCase) == true)
        {
            context.Response.Headers.CacheControl = "no-store, no-cache, must-revalidate";
            context.Response.Headers.Pragma = "no-cache";
            context.Response.Headers.Expires = "0";
        }
        return Task.CompletedTask;
    });
    await next();
});

app.UseDefaultFiles(); // Serve Angular index.html at the site root
app.UseStaticFiles(); // Serve compiled Angular assets from wwwroot
app.MapControllers(); // This says, please use routes from the attributes [Route], [HttpGet] etc.
// Only serve the SPA shell for non-API browser routes. Unknown API routes must stay 404.
app.MapFallbackToFile("index.html");

app.Run();

// NuGet packages: Azure.Identity, Azure.ResourceManager.Quota

// Expose the entry point to WebApplicationFactory in integration tests.
public partial class Program { }
