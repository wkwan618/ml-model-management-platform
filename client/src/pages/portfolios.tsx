import { useState } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { queryClient, apiRequest } from "@/lib/queryClient";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useToast } from "@/hooks/use-toast";
import { Plus, Pencil, Trash2, FolderOpen, Copy } from "lucide-react";
import type { Portfolio } from "@shared/schema";

const portfolioFormSchema = z.object({
  name: z.string().min(1, "Portfolio name is required").max(100, "Name is too long"),
  tickers: z.string().min(1, "At least one ticker is required"),
  description: z.string().optional(),
});

type PortfolioFormData = z.infer<typeof portfolioFormSchema>;

export default function PortfoliosPage() {
  const { toast } = useToast();
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false);
  const [isEditDialogOpen, setIsEditDialogOpen] = useState(false);
  const [editingPortfolio, setEditingPortfolio] = useState<Portfolio | null>(null);

  const { data: portfolios = [], isLoading } = useQuery<Portfolio[]>({
    queryKey: ["/api/portfolios"],
  });

  const createForm = useForm<PortfolioFormData>({
    resolver: zodResolver(portfolioFormSchema),
    defaultValues: {
      name: "",
      tickers: "",
      description: "",
    },
  });

  const editForm = useForm<PortfolioFormData>({
    resolver: zodResolver(portfolioFormSchema),
    defaultValues: {
      name: "",
      tickers: "",
      description: "",
    },
  });

  const createMutation = useMutation({
    mutationFn: async (data: PortfolioFormData) => {
      const tickersArray = data.tickers.split(',').map(t => t.trim()).filter(Boolean);
      return apiRequest("/api/portfolios", {
        method: "POST",
        body: JSON.stringify({
          name: data.name,
          tickers: tickersArray,
          description: data.description || null,
        }),
        headers: { "Content-Type": "application/json" },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["/api/portfolios"] });
      setIsCreateDialogOpen(false);
      createForm.reset();
      toast({
        title: "Portfolio created",
        description: "Your portfolio has been created successfully.",
      });
    },
    onError: () => {
      toast({
        title: "Error",
        description: "Failed to create portfolio. Please try again.",
        variant: "destructive",
      });
    },
  });

  const updateMutation = useMutation({
    mutationFn: async ({ id, data }: { id: number; data: PortfolioFormData }) => {
      const tickersArray = data.tickers.split(',').map(t => t.trim()).filter(Boolean);
      return apiRequest(`/api/portfolios/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: data.name,
          tickers: tickersArray,
          description: data.description || null,
        }),
        headers: { "Content-Type": "application/json" },
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["/api/portfolios"] });
      setIsEditDialogOpen(false);
      setEditingPortfolio(null);
      editForm.reset();
      toast({
        title: "Portfolio updated",
        description: "Your portfolio has been updated successfully.",
      });
    },
    onError: () => {
      toast({
        title: "Error",
        description: "Failed to update portfolio. Please try again.",
        variant: "destructive",
      });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => {
      return apiRequest(`/api/portfolios/${id}`, {
        method: "DELETE",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["/api/portfolios"] });
      toast({
        title: "Portfolio deleted",
        description: "Your portfolio has been deleted successfully.",
      });
    },
    onError: () => {
      toast({
        title: "Error",
        description: "Failed to delete portfolio. Please try again.",
        variant: "destructive",
      });
    },
  });

  const handleEdit = (portfolio: Portfolio) => {
    setEditingPortfolio(portfolio);
    editForm.reset({
      name: portfolio.name,
      tickers: portfolio.tickers.join(', '),
      description: portfolio.description || "",
    });
    setIsEditDialogOpen(true);
  };

  const handleDelete = (portfolio: Portfolio) => {
    if (window.confirm(`Are you sure you want to delete "${portfolio.name}"?`)) {
      deleteMutation.mutate(portfolio.id);
    }
  };

  const handleDuplicate = (portfolio: Portfolio) => {
    createForm.reset({
      name: `${portfolio.name} (Copy)`,
      tickers: portfolio.tickers.join(', '),
      description: portfolio.description || "",
    });
    setIsCreateDialogOpen(true);
  };

  return (
    <div className="container mx-auto py-8 px-4">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h1 className="text-3xl font-bold">Portfolio Manager</h1>
          <p className="text-muted-foreground mt-2">
            Save and manage your custom ticker lists
          </p>
        </div>
        <Dialog open={isCreateDialogOpen} onOpenChange={setIsCreateDialogOpen}>
          <DialogTrigger asChild>
            <Button data-testid="button-create-portfolio">
              <Plus className="mr-2 h-4 w-4" />
              New Portfolio
            </Button>
          </DialogTrigger>
          <DialogContent className="sm:max-w-[500px]">
            <DialogHeader>
              <DialogTitle>Create New Portfolio</DialogTitle>
              <DialogDescription>
                Add a new portfolio with a custom list of tickers
              </DialogDescription>
            </DialogHeader>
            <Form {...createForm}>
              <form onSubmit={createForm.handleSubmit((data) => createMutation.mutate(data))} className="space-y-4">
                <FormField
                  control={createForm.control}
                  name="name"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Portfolio Name</FormLabel>
                      <FormControl>
                        <Input 
                          placeholder="e.g., Tech Leaders" 
                          {...field}
                          data-testid="input-portfolio-name"
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={createForm.control}
                  name="tickers"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Tickers (comma-separated)</FormLabel>
                      <FormControl>
                        <Textarea
                          placeholder="e.g., AAPL, MSFT, GOOGL, AMZN"
                          {...field}
                          data-testid="input-portfolio-tickers"
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={createForm.control}
                  name="description"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Description (optional)</FormLabel>
                      <FormControl>
                        <Textarea
                          placeholder="Add notes about this portfolio..."
                          {...field}
                          data-testid="input-portfolio-description"
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <DialogFooter>
                  <Button 
                    type="submit" 
                    disabled={createMutation.isPending}
                    data-testid="button-save-portfolio"
                  >
                    {createMutation.isPending ? "Creating..." : "Create Portfolio"}
                  </Button>
                </DialogFooter>
              </form>
            </Form>
          </DialogContent>
        </Dialog>
      </div>

      {isLoading ? (
        <Card>
          <CardContent className="py-12">
            <div className="text-center text-muted-foreground">
              Loading portfolios...
            </div>
          </CardContent>
        </Card>
      ) : portfolios.length === 0 ? (
        <Card>
          <CardContent className="py-12">
            <div className="text-center">
              <FolderOpen className="mx-auto h-12 w-12 text-muted-foreground mb-4" />
              <h3 className="text-lg font-semibold mb-2">No portfolios yet</h3>
              <p className="text-muted-foreground mb-4">
                Create your first portfolio to get started
              </p>
              <Button onClick={() => setIsCreateDialogOpen(true)} data-testid="button-create-first-portfolio">
                <Plus className="mr-2 h-4 w-4" />
                Create Portfolio
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {portfolios.map((portfolio) => (
            <Card key={portfolio.id} data-testid={`card-portfolio-${portfolio.id}`}>
              <CardHeader>
                <CardTitle className="text-xl">{portfolio.name}</CardTitle>
                <CardDescription>
                  {portfolio.tickers.length} ticker{portfolio.tickers.length !== 1 ? 's' : ''}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="space-y-4">
                  <div>
                    <p className="text-sm font-medium mb-2">Tickers:</p>
                    <p className="text-sm text-muted-foreground break-words">
                      {portfolio.tickers.join(', ')}
                    </p>
                  </div>
                  {portfolio.description && (
                    <div>
                      <p className="text-sm font-medium mb-2">Description:</p>
                      <p className="text-sm text-muted-foreground">
                        {portfolio.description}
                      </p>
                    </div>
                  )}
                  <div className="flex gap-2 pt-2 flex-wrap">
                    <Button 
                      variant="outline" 
                      size="sm" 
                      onClick={() => handleDuplicate(portfolio)}
                      data-testid={`button-duplicate-${portfolio.id}`}
                    >
                      <Copy className="mr-2 h-3 w-3" />
                      Duplicate
                    </Button>
                    <Button 
                      variant="outline" 
                      size="sm" 
                      onClick={() => handleEdit(portfolio)}
                      data-testid={`button-edit-${portfolio.id}`}
                    >
                      <Pencil className="mr-2 h-3 w-3" />
                      Edit
                    </Button>
                    <Button 
                      variant="outline" 
                      size="sm" 
                      onClick={() => handleDelete(portfolio)}
                      data-testid={`button-delete-${portfolio.id}`}
                    >
                      <Trash2 className="mr-2 h-3 w-3" />
                      Delete
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={isEditDialogOpen} onOpenChange={setIsEditDialogOpen}>
        <DialogContent className="sm:max-w-[500px]">
          <DialogHeader>
            <DialogTitle>Edit Portfolio</DialogTitle>
            <DialogDescription>
              Update your portfolio details
            </DialogDescription>
          </DialogHeader>
          <Form {...editForm}>
            <form 
              onSubmit={editForm.handleSubmit((data) => {
                if (editingPortfolio) {
                  updateMutation.mutate({ id: editingPortfolio.id, data });
                }
              })} 
              className="space-y-4"
            >
              <FormField
                control={editForm.control}
                name="name"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Portfolio Name</FormLabel>
                    <FormControl>
                      <Input 
                        placeholder="e.g., Tech Leaders" 
                        {...field}
                        data-testid="input-edit-portfolio-name"
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={editForm.control}
                name="tickers"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Tickers (comma-separated)</FormLabel>
                    <FormControl>
                      <Textarea
                        placeholder="e.g., AAPL, MSFT, GOOGL, AMZN"
                        {...field}
                        data-testid="input-edit-portfolio-tickers"
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <FormField
                control={editForm.control}
                name="description"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>Description (optional)</FormLabel>
                    <FormControl>
                      <Textarea
                        placeholder="Add notes about this portfolio..."
                        {...field}
                        data-testid="input-edit-portfolio-description"
                      />
                    </FormControl>
                    <FormMessage />
                  </FormItem>
                )}
              />
              <DialogFooter>
                <Button 
                  type="submit" 
                  disabled={updateMutation.isPending}
                  data-testid="button-save-edit-portfolio"
                >
                  {updateMutation.isPending ? "Saving..." : "Save Changes"}
                </Button>
              </DialogFooter>
            </form>
          </Form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
